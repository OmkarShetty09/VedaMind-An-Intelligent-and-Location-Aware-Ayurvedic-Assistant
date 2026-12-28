"""Test environment: no real keys, no network, fail fast on external calls."""

import json

import pytest


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    """Set safe env defaults and restore original state after each test."""
    defaults = {
        "VECTOR_STORE": "pgvector",
        "RAG_ADMIN_TOKEN": "test-token",
        "OPENAI_API_KEY": "",
        "GEMINI_API_KEY": "",
        "GROQ_API_KEY": "",
        "OLLAMA_BASE_URL": "http://localhost:11434/v1",
        "DATABASE_URL": "postgresql://x:x@localhost:5432/nope",
        "REDIS_URL": "redis://localhost:6399/0",
        "RERANKER_ENABLED": "false",
        "BACKEND_GUARDRAIL_URL": "http://backend.test/check",
    }
    for key, value in defaults.items():
        monkeypatch.setenv(key, value)

    from app.config import get_settings
    get_settings.cache_clear()

    yield

    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _reset_singletons():
    """Reset all module-level singletons before each test."""
    from app.llm import cache as llm_cache
    from app.llm import token_budget
    from app.retrieval import deps_store, reranker

    deps_store.reset_store()
    llm_cache.reset_cache()
    token_budget.reset_cache()
    reranker.reset_reranker()

    yield

    deps_store.reset_store()
    llm_cache.reset_cache()
    token_budget.reset_cache()
    reranker.reset_reranker()


class Pipeline:
    """The answer pipeline with its four outside services faked: safety check, search, AI and cache."""

    def __init__(self):
        self.passages = []
        self.answers = ["Some answer [S1]."]  # one per AI call; the last one repeats
        self.relevant = True
        self.chunks = 100
        self.verdict = None  # callable(text, text_is_answer) -> GuardrailResult
        self.checks = []  # (text, text_is_answer) of every safety check
        self.prompts = []  # messages of every AI call
        self.cache = {}

    def run(self, message, context=None, **kwargs):
        from app.core import orchestrator

        frames = list(orchestrator.run(message, context or {}, **kwargs))
        return [json.loads(f[len("data: "):]) for f in frames if f.startswith("data: ")]

    @staticmethod
    def text(events):
        return "".join(e["delta"] for e in events if e["type"] == "token")

    @staticmethod
    def last(events, kind):
        return [e for e in events if e["type"] == kind][-1]


@pytest.fixture
def pipeline(monkeypatch):
    from app.core import orchestrator
    from app.guardrails.decision import GuardrailResult
    from app.retrieval.stores.base import Passage

    fake = Pipeline()
    fake.passages = [Passage("c1", "Haridra is warming and bitter.", {"source": "s"}, 0.9)]

    class Store:
        def count_chunks(self):
            return fake.chunks

    def check(text, context, conversation_id=None, message_id=None, *, text_is_answer=False):
        fake.checks.append((text, text_is_answer))
        if fake.verdict:
            return fake.verdict(text, text_is_answer)
        return GuardrailResult("pass", "none", "no_rule_found", [])

    def generate(messages, tier="primary", used=None, **_kwargs):
        answer = fake.answers[min(len(fake.prompts), len(fake.answers) - 1)]
        fake.prompts.append(messages)
        if isinstance(answer, Exception):
            raise answer
        for piece in [answer] if isinstance(answer, str) else answer:
            if isinstance(piece, Exception):
                raise piece
            if used is not None:
                used["model"] = "fake/model"
            yield piece

    monkeypatch.setattr(orchestrator, "get_store", Store)
    monkeypatch.setattr(orchestrator, "retrieve", lambda query, herbs=(): fake.passages)
    monkeypatch.setattr(orchestrator, "is_relevant", lambda *a: fake.relevant)
    monkeypatch.setattr(orchestrator.rules_client, "check", check)
    monkeypatch.setattr(orchestrator.router, "generate", generate)
    monkeypatch.setattr(orchestrator.llm_cache, "get_cached", fake.cache.get)
    monkeypatch.setattr(orchestrator.llm_cache, "set_cached", lambda key, value, ttl: fake.cache.update({key: value}))
    return fake
