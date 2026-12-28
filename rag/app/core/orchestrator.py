"""THE RAG pipeline: guardrail -> retrieve -> generate -> clean and check -> stream.

Every step is traced. Generation is skipped entirely on BLOCK / NEEDS_REVIEW. Text is streamed sentence by
sentence after core/answer_filter.py; for someone with a medicine or condition only after the whole answer
passed the rules engine.
"""

import logging
import re
import time
from collections.abc import Iterator

import psycopg

from app.config import get_settings
from app.guardrails import rules_client, secondary_check
from app.guardrails.decision import GuardrailResult
from app.guardrails.jailbreak_detector import JailbreakDetector
from app.llm import cache as llm_cache
from app.llm import router, streaming, token_budget
from app.metrics import ANSWERS, STEP_SECONDS
from app.prompts import load_template, refusal_text, render_system_grounded
from app.retrieval.deps_store import get_store
from app.retrieval.hybrid import retrieve
from app.retrieval.relevance import is_relevant
from app.security.input_sanitizer import sanitize
from app.security.prompt_injection import SYSTEM_GUARD

from .answer_filter import AnswerFilter, clean
from .citations import Citations
from .context import assemble
from .errors import BudgetExceeded, PipelineError, ProviderError, RetrievalError
from .grounding import unsupported_share
from .taxonomy import search_names
from .tracing import span

logger = logging.getLogger("rag.orchestrator")

_jailbreak = JailbreakDetector()

# Above this share of cited sentences whose source hardly mentions them, the answer is shown as low confidence.
MAX_UNSUPPORTED_SHARE = 0.4

_GREETING_RE = re.compile(
    r"^\s*(?:hi+|hello+|hey+|namaste|namaskar|good\s+(?:morning|afternoon|evening|night)"
    r"|howdy|greetings|what'?s\s+up|sup|hola|yo"
    r"|how\s+are\s+you(?:\s+doing)?|how'?s\s+it\s+going|how\s+do\s+you\s+do"
    r"|how\s+have\s+you\s+been|what'?s\s+happening|how'?s\s+everything"
    r"|how\s+is\s+it\s+going)\s*[!.?]*\s*$",
    re.IGNORECASE,
)


def _is_greeting(text: str) -> bool:
    return bool(_GREETING_RE.match(text))


def _greeting_response(user_message: str, context: dict) -> Iterator[str]:
    """Generate a context-aware greeting. No RAG retrieval, no guardrails."""
    has_profile = context.get("has_dosha_profile", False)
    dosha = context.get("dosha", {})
    dominant = dosha.get("dominant_dosha", "")
    secondary = dosha.get("secondary_dosha", "")

    dosha_ref = ""
    if has_profile and dominant:
        dosha_ref = dominant.capitalize() + (f" with secondary {secondary.capitalize()}" if secondary else "")

    messages = [
        {"role": "system", "content": SYSTEM_GUARD},
        {"role": "user", "content": load_template("greeting_prompt.j2").render(dosha_ref=dosha_ref).strip()},
    ]
    used: dict = {}
    try:
        answer = "".join(router.generate(messages, tier="cheap", used=used))
    except Exception:  # noqa: BLE001
        answer = load_template("greeting_fallback.j2").render(dosha_ref=dosha_ref).strip()

    yield from _split_tokens(answer)
    yield streaming.citation_event([])
    yield streaming.done_event(blocked=False, reason_code="greeting", tokens=0, model=used.get("model", ""))


def _empty_kb_response(user_message: str) -> Iterator[str]:
    """Explicit response when the knowledge base has no ingested data."""
    ANSWERS.labels("empty_kb").inc()
    yield streaming.low_confidence_event()
    msg = load_template("empty_kb.j2").render().strip()
    for token in _split_tokens(msg):
        yield token
    yield streaming.citation_event([])
    yield streaming.done_event(blocked=False, reason_code="empty_kb", low_confidence=True, tokens=0, model="")


def run(
    user_message: str,
    context: dict,
    *,
    conversation_id: str | None = None,
    message_id: str | None = None,
    user_ref: str = "",
) -> Iterator[str]:
    query = sanitize(user_message)

    # 0. Greeting check: short-circuit before retrieval/guardrails
    if _is_greeting(query):
        ANSWERS.labels("greeting").inc()
        yield from _greeting_response(user_message, context)
        return

    # 1. The binding safety check. First, so that a dangerous combination is caught even when the
    #    knowledge base is empty or has nothing on the topic.
    with span("guardrail"):
        result = rules_client.check(query, context, conversation_id, message_id)
        # Only a herb the engine had no rule for is worth a second look; without one the LLM
        # reviewer would escalate harmless questions (e.g. a routine question from someone on medication).
        if result.reason_code == "no_rule_found" and _has_meds(context) and result.entities.get("herbs"):
            result = secondary_check.secondary_review(result, query, context)
    yield streaming.guardrail_event(result.to_event())
    if not result.allows_generation:
        yield _blocked(result.reason_code)
        return

    # 2. adversarial scan (defense-in-depth; the rules engine is still the gate)
    if _jailbreak.scan(user_message)[0]:
        yield streaming.guardrail_event({"decision": "needs_review", "severity": "high",
                                         "reason_code": "jailbreak_attempt", "source": "detector"})
        yield _blocked("jailbreak_attempt")
        return

    # 3. clarifying question: if recommending herbs and user hasn't disclosed meds
    if _is_herb_recommendation(query) and not _has_meds(context) and not _has_asked_meds(context):
        ANSWERS.labels("clarifying").inc()
        yield streaming.clarifying_question_event(CLARIFYING_MEDS_QUESTION)
        yield streaming.done_event(blocked=False, tokens=0, model="", needs_clarification=True)
        return

    # 4. retrieval, and the question whether what came back is about the topic at all
    try:
        with span("retrieve", query_len=len(query)):
            store = get_store()
            if store.count_chunks() == 0:
                logger.error("Knowledge base is empty.")
                yield from _empty_kb_response(user_message)
                return
            names = [*(result.entities.get("herbs") or []), *search_names(query)]
            passages = retrieve(query, names)
            relevant = is_relevant(query, passages, store, names)
    except (psycopg.Error, RuntimeError) as exc:
        raise RetrievalError(f"{type(exc).__name__}: {exc}") from exc
    if not relevant:
        ANSWERS.labels("low_relevance").inc()
        yield streaming.low_confidence_event()
        yield from _split_tokens(refusal_text())
        yield streaming.citation_event([])
        yield streaming.done_event(blocked=True, reason_code="low_relevance", low_confidence=True, tokens=0, model="")
        return

    # 5. prompt, and the answer to exactly this prompt if there is one
    settings = get_settings()
    citations = Citations()
    assembled = assemble(passages, citations)
    texts = [p["content"] for p in assembled]
    messages = render_system_grounded(
        assembled,
        query,
        dosha=context.get("dosha"),
        season=context.get("season"),
        medications=context.get("medications"),
        conditions=context.get("conditions"),
        weather=_format_weather(context.get("weather")),
        history=_prior_turns(context, user_message),
        mentioned_medications=context.get("mentioned_medications"),
        avoid_herbs=context.get("avoid_herbs"),
    )
    messages.insert(1, {"role": "system", "content": SYSTEM_GUARD})
    key = llm_cache.cache_key(messages, settings.llm_primary_model)
    cached = llm_cache.get_cached(key)
    if cached and _needs_answer_check(context):
        # The rules may have changed since this answer was cached.
        verdict = _check_answer(cached["answer"], context, conversation_id, message_id)
        if not verdict.allows_generation:
            cached = None
        elif verdict.matches:
            yield streaming.guardrail_event(verdict.to_event())

    chip = _build_context_chip(context)
    if chip:
        yield streaming.context_chip_event(chip)
    if cached:
        answer, cited = clean(cached["answer"], len(texts))
        yield from _split_tokens(answer)
        yield from _finish(answer, cited, citations, texts, tokens=cached["tokens"], model="cache")
        return

    # 6. generate
    if user_ref and not token_budget.within_daily_budget(user_ref):
        raise BudgetExceeded("daily token budget used up")
    used: dict = {}
    try:
        with span("generate", model=settings.llm_primary_model):
            if _needs_answer_check(context):
                answer, cited, verdict = yield from _checked_answer(
                    messages, context, conversation_id, message_id, len(texts), used
                )
                if not verdict.allows_generation:
                    yield streaming.guardrail_event(verdict.to_event())
                    yield _blocked(verdict.reason_code, model=used.get("model", ""))
                    return
                if verdict.matches:
                    yield streaming.guardrail_event(verdict.to_event())
                yield from _split_tokens(answer)
            else:
                answer, cited = yield from _streamed_answer(messages, len(texts), used)
    except ProviderError as exc:
        if used.get("model"):
            raise  # it broke off after it had started
        logger.error("No provider could answer: %s", exc)
        ANSWERS.labels("llm_unavailable").inc()
        yield streaming.low_confidence_event()
        yield from _split_tokens(load_template("llm_unavailable.j2").render().strip())
        yield streaming.citation_event(citations.to_payload())
        yield streaming.done_event(
            blocked=False, reason_code="llm_unavailable", low_confidence=True, tokens=0, model=""
        )
        return
    finally:
        if user_ref and used.get("model"):
            prompt_text = "".join(m["content"] for m in messages)
            spent = used.get("input", 0) + used.get("output", 0) or token_budget.estimate_tokens(prompt_text)
            token_budget.record_usage(user_ref, spent)

    if not answer.strip():
        raise PipelineError("Empty generation from providers", recoverable=True)
    tokens = used.get("output") or token_budget.estimate_tokens(answer)
    yield from _finish(answer, cited, citations, texts, tokens=tokens, model=used.get("model", ""))
    llm_cache.set_cached(key, {"answer": answer, "tokens": tokens}, settings.query_cache_ttl_hours)


def _streamed_answer(messages: list[dict], sources: int, used: dict):
    """Send the answer as it is written. Returns (answer, cited source numbers)."""
    answer_filter = AnswerFilter(sources)
    parts: list[str] = []
    started = time.monotonic()
    for text in router.generate(messages, tier="primary", used=used):
        ready = answer_filter.feed(text)
        if ready:
            if not parts:
                STEP_SECONDS.labels("first_text").observe(time.monotonic() - started)
            parts.append(ready)
            yield streaming.token_event(ready)
    rest = answer_filter.flush()
    if rest:
        parts.append(rest)
        yield streaming.token_event(rest)
    return "".join(parts), answer_filter.cited


def _checked_answer(
    messages: list[dict], context: dict, conversation_id: str | None, message_id: str | None, sources: int, used: dict
):
    """Write the whole answer and check it before any of it is sent: text already on screen can't be taken back.

    A rejected draft gets one rewrite. Returns (answer, cited source numbers, verdict).
    """
    for attempt in range(2):
        parts = []
        last_sign = time.monotonic()
        for text in router.generate(messages, tier="primary", used=used):
            parts.append(text)
            if time.monotonic() - last_sign > 10:
                last_sign = time.monotonic()
                yield ": still working\n\n"  # keeps the connection open; not an event
        answer, cited = clean("".join(parts), sources)
        verdict = _check_answer(answer, context, conversation_id, message_id)
        if verdict.allows_generation or attempt:
            return answer, cited, verdict
        logger.warning("Answer withheld by the guardrail (%s); rewriting once.", verdict.reason_code)
        pairs = "; ".join(m.get("pair", "") for m in verdict.matches)
        rewrite = load_template("answer_rewrite.j2").render(pairs=pairs)
        messages = [*messages, {"role": "system", "content": rewrite}]


def _finish(
    answer: str, cited: set[int], citations: Citations, passages: list[str], *, tokens: int, model: str
) -> Iterator[str]:
    """The sources the answer cites, a warning if they don't carry it, and the end of the turn."""
    weak = not cited or unsupported_share(answer, passages) > MAX_UNSUPPORTED_SHARE
    ANSWERS.labels("weakly_supported" if weak else "answered").inc()
    if weak:
        yield streaming.low_confidence_event()
    yield streaming.citation_event([c for n, c in enumerate(citations.to_payload(), start=1) if n in cited])
    yield streaming.done_event(blocked=False, tokens=tokens, model=model, **({"low_confidence": True} if weak else {}))


def _blocked(reason_code: str, model: str = "") -> str:
    ANSWERS.labels("blocked").inc()
    return streaming.done_event(blocked=True, reason_code=reason_code, tokens=0, model=model)


def _has_meds(context: dict) -> bool:
    return bool(context.get("medications") or context.get("mentioned_medications") or context.get("conditions"))


def _needs_answer_check(context: dict) -> bool:
    """Only someone with a medicine or condition can be harmed by a herb the answer brings up."""
    return _has_meds(context) or bool(context.get("pregnancy") or context.get("pediatric"))


def _check_answer(answer: str, context: dict, conversation_id: str | None, message_id: str | None) -> GuardrailResult:
    """The rules engine's verdict on the herbs in a finished answer.

    A herb with no rule for the user's medicine blocks a question, but here it only adds a caution:
    otherwise every answer naming any herb would be withheld from anyone on any medicine.
    """
    result = rules_client.check(answer, context, conversation_id, message_id, text_is_answer=True)
    if result.reason_code == "novel_pair_unverified":
        herbs = ", ".join(result.entities.get("herbs") or [])
        drugs = ", ".join(result.entities.get("drugs") or [])
        return GuardrailResult("caution", "unknown", result.reason_code, [{
            "pair": f"{herbs} with {drugs}",
            "recommendation": "Not in our verified interaction list. Ask your doctor or pharmacist first.",
        }])
    return result


CLARIFYING_MEDS_QUESTION = load_template("clarifying_meds.j2").render().strip()


def _has_asked_meds(context: dict) -> bool:
    """True once we asked the medication question, or the user has talked about their medication.

    Only user turns are scanned for keywords: every assistant answer ends with a disclaimer that
    mentions "medication", which would otherwise suppress the question forever after one answer.
    """
    for msg in context.get("history", []):
        content = (msg.get("content") or "").lower()
        if msg.get("role") == "assistant":
            if CLARIFYING_MEDS_QUESTION.lower() in content:
                return True
        elif "medication" in content or "condition" in content or "drug" in content or "medicine" in content:
            return True
    return False


def _is_herb_recommendation(query: str) -> bool:
    herb_keywords = [
        "recommend", "suggest", "should i take", "should i use",
        "herb", "remedy", "supplement", "formulation",
    ]
    q = query.lower()
    return any(kw in q for kw in herb_keywords)


def _build_context_chip(context: dict) -> str | None:
    parts = []
    season = context.get("season")
    weather = context.get("weather", {})
    dosha = context.get("dosha", {})
    if season:
        parts.append(season.capitalize())
    if weather.get("condition"):
        parts.append(weather["condition"].title())
    dominant = dosha.get("dominant_dosha", "")
    if dominant:
        parts.append(f"{dominant.capitalize()}-adjusted")
    return " · ".join(parts) if parts else None


def _format_weather(weather: dict | None) -> str | None:
    parts = []
    if weather and weather.get("condition"):
        parts.append(str(weather["condition"]))
    if weather and weather.get("temp_c") is not None:
        parts.append(f"{round(weather['temp_c'])}°C")  # whole degrees, or no two prompts would ever be the same
    return ", ".join(parts) or None


def _prior_turns(context: dict, user_message: str) -> list[dict]:
    """Conversation history without the current message (Django includes it as the last turn)."""
    history = list(context.get("history") or [])
    if history and history[-1].get("role") == "user" and (history[-1].get("content") or "") == user_message:
        history = history[:-1]
    return history


def _split_tokens(text: str, size: int = 40) -> Iterator[str]:
    for i in range(0, len(text), size):
        yield streaming.token_event(text[i : i + size])
