"""Provider streams: half an answer is an error, usage is counted, overload is retried once."""

import json

import pytest

from app.core.errors import ProviderError
from app.ingestion import embeddings
from app.llm import router
from app.llm.providers import gemini_provider, openai_provider
from app.llm.providers.gemini_provider import GeminiProvider
from app.llm.providers.groq_provider import GroqProvider

ASK = [{"role": "user", "content": "hi"}]


class Stream:
    status_code = 200

    def __init__(self, chunks):
        self.lines = [f"data: {c if isinstance(c, str) else json.dumps(c)}" for c in chunks]

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def iter_lines(self):
        return iter(self.lines)


def gemini_chunk(text="", finish=None, usage=None):
    candidate = {"content": {"parts": [{"text": text}]}} | ({"finishReason": finish} if finish else {})
    return {"candidates": [candidate]} | ({"usageMetadata": usage} if usage else {})


def groq_chunk(text=None, finish=None, **extra):
    return {"choices": [{"delta": {"content": text}, "finish_reason": finish}], **extra}


GEMINI = (gemini_provider, lambda: GeminiProvider("A" * 30, "m"), gemini_chunk, "STOP", "MAX_TOKENS")
GROQ = (openai_provider, lambda: GroqProvider("g" * 30, "m", "http://groq.test"), groq_chunk, "stop", "length")


@pytest.mark.parametrize(("module", "make", "chunk", "complete", "cut"), [GEMINI, GROQ])
def test_cut_off_answers_raise(monkeypatch, module, make, chunk, complete, cut):
    def answer(*chunks):
        monkeypatch.setattr(module.httpx, "stream", lambda *a, **k: Stream(chunks))
        return list(make().generate(ASK))

    assert answer(chunk("Hel"), chunk("lo", complete)) == ["Hel", "lo"]
    for chunks in ([chunk("Hel"), chunk("lo", cut)], [chunk("Hello")]):
        with pytest.raises(ProviderError, match="ended early"):
            answer(*chunks)


def test_token_usage_is_reported(monkeypatch):
    usage = {"promptTokenCount": 50, "candidatesTokenCount": 7, "thoughtsTokenCount": 3}
    stream = Stream([gemini_chunk("Hi", "STOP", usage)])
    monkeypatch.setattr(gemini_provider.httpx, "stream", lambda *a, **k: stream)
    used = {}
    monkeypatch.setattr(router, "get_provider", lambda tier: GeminiProvider("A" * 30, "m"))
    assert "".join(router.generate(ASK, used=used)) == "Hi"
    assert used == {"model": "gemini/m", "input": 50, "output": 10}


@pytest.mark.parametrize(("status", "calls"), [(503, 2), (401, 1), (429, 1)])
def test_only_an_overload_is_retried(monkeypatch, status, calls):
    seen = []

    class Provider:
        name = default_model = "p"

        def generate(self, messages, model=None, usage=None):
            seen.append(1)
            raise ProviderError("x", "p", status=status)
            yield

    monkeypatch.setattr(router.time, "sleep", lambda s: None)
    monkeypatch.setattr(router, "_TIER_CHAIN", {"primary": ["primary"]})
    monkeypatch.setattr(router, "get_provider", lambda tier: Provider())
    with pytest.raises(ProviderError):
        list(router.generate(ASK))
    assert len(seen) == calls


def test_question_embedding_never_waits_out_a_rate_limit(monkeypatch):
    """It used to sleep up to 135 seconds, with the user waiting."""
    from app.config import get_settings

    monkeypatch.setenv("GEMINI_API_KEY", "A" * 30)
    get_settings.cache_clear()
    calls = []

    class Limited:
        status_code, text = 429, "quota"

    monkeypatch.setattr(embeddings.httpx, "post", lambda *a, **k: calls.append(k["timeout"]) or Limited())
    monkeypatch.setattr(embeddings.time, "sleep", lambda s: pytest.fail("must not wait"))
    with pytest.raises(embeddings.EmbeddingUnavailable):
        embeddings.embed_query("What is vata?")
    assert calls == [8.0]


def test_ollama_works_over_real_http_without_a_key():
    """The keyless header was only ever tested with httpx replaced, which hid that httpx rejects it."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from app.llm.providers.ollama_provider import OllamaProvider

    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(self.headers.get("Authorization"))
            chunk = {"choices": [{"delta": {"content": "Agni is digestive fire."}, "finish_reason": "stop"}]}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n".encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        provider = OllamaProvider(base_url=f"http://127.0.0.1:{server.server_port}/v1")
        assert "".join(provider.generate([{"role": "user", "content": "What is agni?"}])) == "Agni is digestive fire."
    finally:
        server.shutdown()
    assert seen == [None]
