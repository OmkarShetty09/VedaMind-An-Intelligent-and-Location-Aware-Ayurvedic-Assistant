"""The answer is checked before it reaches anyone who takes a medicine.

The pre-generation check reads the question. Nothing used to read the answer, so a herb the
assistant chose itself was never compared against the user's medicines.
"""

import json

import pytest

from app.core import orchestrator
from app.guardrails.decision import GuardrailResult
from app.retrieval.stores.base import Passage


class FakeStore:
    def count_chunks(self):
        return 100

    def search_sparse(self, query, k, filters=None):
        return []


def collect(events):
    return [json.loads(e[len("data: ") :]) for e in events]


@pytest.fixture
def pipeline(monkeypatch):
    """A pipeline that retrieves one good passage and answers with a fixed sentence."""
    from app.llm import cache as llm_cache

    passage = Passage(chunk_id="c1", text="Haridra is warming.", metadata={"source": "s"}, score=0.9)
    monkeypatch.setattr(orchestrator, "get_store", lambda: FakeStore())
    monkeypatch.setattr(orchestrator, "embed_query", lambda q: [0.5] * 8)
    monkeypatch.setattr(orchestrator, "hybrid_search", lambda e, q, f: [passage])
    monkeypatch.setattr(orchestrator, "rerank", lambda ps, q: ps)
    monkeypatch.setattr(orchestrator.rules_client, "check", lambda *a, **k: GuardrailResult("pass", "none", "no_rule_found", []))
    monkeypatch.setattr(llm_cache, "get_cached", lambda key: None)
    monkeypatch.setattr(llm_cache, "set_cached", lambda key, payload, ttl: None)

    answers = ["Turmeric is warming [S1]."]
    monkeypatch.setattr(orchestrator.router, "generate", lambda messages, tier, **kw: iter([answers[0]]))
    return answers


def with_answer_verdict(monkeypatch, verdict):
    """Make the answer check (text_is_answer=True) return `verdict`; questions keep passing."""
    def check(text, context, conversation_id=None, message_id=None, *, text_is_answer=False):
        if text_is_answer:
            return verdict
        return GuardrailResult("pass", "none", "no_rule_found", [])

    monkeypatch.setattr(orchestrator.rules_client, "check", check)


def test_no_medicines_means_the_answer_streams_straight_through(pipeline, monkeypatch):
    calls = []
    monkeypatch.setattr(
        orchestrator.rules_client,
        "check",
        lambda *a, **k: calls.append(k.get("text_is_answer", False)) or GuardrailResult("pass", "none", "no_rule_found", []),
    )
    events = collect(list(orchestrator.run("tell me about turmeric", {})))
    assert "Turmeric" in "".join(e["delta"] for e in events if e["type"] == "token")
    assert calls == [False], "an answer check costs a round trip; skip it when the user takes nothing"


def test_an_answer_that_hits_the_users_medicine_is_withheld(pipeline, monkeypatch):
    blocked = GuardrailResult(
        "block", "high", "interaction_high_or_severe", [{"pair": "turmeric <-> warfarin", "recommendation": "Do not combine."}]
    )
    with_answer_verdict(monkeypatch, blocked)
    events = collect(list(orchestrator.run("what helps my joints?", {"medications": ["warfarin 5 mg"]})))

    assert not [e for e in events if e["type"] == "token"], "no part of a withheld answer may reach the user"
    guardrail = [e for e in events if e["type"] == "guardrail"][-1]
    assert guardrail["decision"] == "block"
    assert guardrail["matches"][0]["pair"] == "turmeric <-> warfarin"
    assert next(e for e in events if e["type"] == "done")["blocked"] is True


def test_a_rejected_answer_is_rewritten_once_before_being_withheld(pipeline, monkeypatch):
    verdicts = [
        GuardrailResult("block", "high", "interaction_high_or_severe", [{"pair": "turmeric <-> warfarin"}]),
        GuardrailResult("pass", "none", "no_rule_found", []),
    ]

    def check(text, context, conversation_id=None, message_id=None, *, text_is_answer=False):
        return verdicts.pop(0) if text_is_answer else GuardrailResult("pass", "none", "no_rule_found", [])

    monkeypatch.setattr(orchestrator.rules_client, "check", check)
    monkeypatch.setattr(
        orchestrator.router, "generate", lambda messages, tier, **kw: iter(["Try a gentle evening routine [S1]."])
    )
    events = collect(list(orchestrator.run("what helps my joints?", {"medications": ["warfarin 5 mg"]})))
    tokens = "".join(e["delta"] for e in events if e["type"] == "token")
    assert "gentle evening routine" in tokens
    assert next(e for e in events if e["type"] == "done")["blocked"] is False


def test_an_unverified_pair_in_an_answer_is_a_caution_not_a_block(pipeline, monkeypatch):
    """Otherwise any herb without a rule would silence every answer for anyone on medication."""
    with_answer_verdict(
        monkeypatch,
        GuardrailResult("needs_review", "unknown", "novel_pair_unverified", [], entities={"herbs": ["garlic"], "drugs": ["warfarin"]}),
    )
    events = collect(list(orchestrator.run("what helps my joints?", {"medications": ["warfarin 5 mg"]})))
    guardrail = [e for e in events if e["type"] == "guardrail"][-1]
    assert guardrail["decision"] == "caution"
    assert "garlic with warfarin" in guardrail["matches"][0]["pair"]
    assert "Turmeric" in "".join(e["delta"] for e in events if e["type"] == "token")
    assert next(e for e in events if e["type"] == "done")["blocked"] is False


def test_a_medicine_named_only_in_the_chat_turns_the_answer_check_on(pipeline, monkeypatch):
    with_answer_verdict(
        monkeypatch, GuardrailResult("block", "high", "interaction_high_or_severe", [{"pair": "turmeric <-> warfarin"}])
    )
    events = collect(list(orchestrator.run("what helps my joints?", {"mentioned_medications": ["warfarin"]})))
    assert not [e for e in events if e["type"] == "token"]
    assert next(e for e in events if e["type"] == "done")["blocked"] is True


def test_the_prompt_names_the_herbs_the_model_must_not_suggest(pipeline, monkeypatch):
    captured = {}
    monkeypatch.setattr(
        orchestrator, "render_system_grounded", lambda items, user, **kw: captured.update(kw) or [{"role": "system", "content": ""}]
    )
    context = {
        "medications": ["warfarin 5 mg"],
        "avoid_herbs": [{"herb": "turmeric", "because": "interacts with your warfarin"}],
    }
    list(orchestrator.run("what helps my joints?", context))
    assert captured["avoid_herbs"] == context["avoid_herbs"]


def test_the_rendered_prompt_forbids_those_herbs():
    from app.prompts import render_system_grounded

    messages = render_system_grounded(
        [{"content": "Haridra is warming.", "metadata": {"source": "s"}, "chunk_id": "c1"}],
        "what helps my joints?",
        medications=["warfarin 5 mg"],
        mentioned_medications=["aspirin"],
        avoid_herbs=[{"herb": "turmeric", "because": "interacts with your warfarin"}],
    )
    system = messages[0]["content"]
    assert "turmeric (interacts with your warfarin)" in system
    assert "Do not name these herbs anywhere" in system
    assert "aspirin" in system, "a medicine named in the chat belongs in the medical context too"
