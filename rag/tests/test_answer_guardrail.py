"""The answer is checked before it reaches anyone who takes a medicine.

The pre-generation check reads the question. Nothing used to read the answer, so a herb the
assistant chose itself was never compared against the user's medicines.
"""

from app.guardrails.decision import GuardrailResult

PASS = GuardrailResult("pass", "none", "no_rule_found", [])
ANSWER = "Turmeric is warming and bitter [S1]."


def with_answer_verdict(pipeline, verdict):
    """Make the answer check (text_is_answer=True) return `verdict`; questions keep passing."""
    pipeline.answers = [ANSWER]
    pipeline.verdict = lambda text, text_is_answer: verdict if text_is_answer else PASS


def test_no_medicines_means_the_answer_streams_straight_through(pipeline):
    pipeline.answers = [ANSWER]
    events = pipeline.run("tell me about turmeric")
    assert "Turmeric" in pipeline.text(events)
    kinds = [is_answer for _, is_answer in pipeline.checks]
    assert kinds == [False], "an answer check costs a round trip; skip it when the user takes nothing"


def test_an_answer_that_hits_the_users_medicine_is_withheld(pipeline):
    blocked = GuardrailResult(
        "block", "high", "interaction_high_or_severe", [{"pair": "turmeric <-> warfarin", "recommendation": "Do not combine."}]
    )
    with_answer_verdict(pipeline, blocked)
    events = pipeline.run("what helps my joints?", {"medications": ["warfarin 5 mg"]})

    assert not [e for e in events if e["type"] == "token"], "no part of a withheld answer may reach the user"
    guardrail = [e for e in events if e["type"] == "guardrail"][-1]
    assert guardrail["decision"] == "block"
    assert guardrail["matches"][0]["pair"] == "turmeric <-> warfarin"
    assert next(e for e in events if e["type"] == "done")["blocked"] is True


def test_a_rejected_answer_is_rewritten_once_before_being_withheld(pipeline):
    verdicts = [GuardrailResult("block", "high", "interaction_high_or_severe", [{"pair": "turmeric <-> warfarin"}]), PASS]
    pipeline.answers = [ANSWER, "Try a gentle evening routine [S1]."]
    pipeline.verdict = lambda text, text_is_answer: verdicts.pop(0) if text_is_answer else PASS
    events = pipeline.run("what helps my joints?", {"medications": ["warfarin 5 mg"]})
    tokens = pipeline.text(events)
    assert "gentle evening routine" in tokens
    assert next(e for e in events if e["type"] == "done")["blocked"] is False


def test_an_unverified_pair_in_an_answer_is_a_caution_not_a_block(pipeline):
    """Otherwise any herb without a rule would silence every answer for anyone on medication."""
    with_answer_verdict(
        pipeline,
        GuardrailResult("needs_review", "unknown", "novel_pair_unverified", [], entities={"herbs": ["garlic"], "drugs": ["warfarin"]}),
    )
    events = pipeline.run("what helps my joints?", {"medications": ["warfarin 5 mg"]})
    guardrail = [e for e in events if e["type"] == "guardrail"][-1]
    assert guardrail["decision"] == "caution"
    assert "garlic with warfarin" in guardrail["matches"][0]["pair"]
    assert "Turmeric" in pipeline.text(events)
    assert next(e for e in events if e["type"] == "done")["blocked"] is False


def test_a_medicine_named_only_in_the_chat_turns_the_answer_check_on(pipeline):
    with_answer_verdict(
        pipeline, GuardrailResult("block", "high", "interaction_high_or_severe", [{"pair": "turmeric <-> warfarin"}])
    )
    events = pipeline.run("what helps my joints?", {"mentioned_medications": ["warfarin"]})
    assert not [e for e in events if e["type"] == "token"]
    assert next(e for e in events if e["type"] == "done")["blocked"] is True


def test_the_prompt_names_the_herbs_the_model_must_not_suggest(pipeline):
    context = {
        "medications": ["warfarin 5 mg"],
        "avoid_herbs": [{"herb": "turmeric", "because": "interacts with your warfarin"}],
    }
    pipeline.run("what helps my joints?", context)
    assert "turmeric (interacts with your warfarin)" in pipeline.prompts[0][0]["content"]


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
