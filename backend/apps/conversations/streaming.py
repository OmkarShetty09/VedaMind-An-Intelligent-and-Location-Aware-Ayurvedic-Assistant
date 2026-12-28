"""SSE encoding + server-side proxy of the RAG /chat stream.

Django acts as the gateway: it authenticates, persists, and forwards to the
internal RAG service, translating its stream events 1:1 to the client.
"""

import json
import logging
import threading
import time

import httpx
from django.conf import settings
from django.db import connection
from django.http import StreamingHttpResponse
from django.utils.crypto import salted_hmac

from apps.core.metrics import CHAT_SECONDS, CHAT_TURNS, EMERGENCIES

logger = logging.getLogger(__name__)

# Turns that are not an answer about Ayurveda: no "what not to take it with" panel.
_NO_CAUTIONS_REASONS = {"greeting", "empty_kb", "llm_unavailable"}

# What the user reads for each failure. The service's own text can name providers and models; it stays in the log.
_ERROR_MESSAGES = {
    "busy": "Many people are asking questions right now. Please try again in a minute.",
    "generation_failed": "The AI service is not answering right now. Please try again in a few minutes.",
    "answer_incomplete": "The answer stopped before it was finished, so don't rely on it. Please ask again.",
    "retrieval_failed": "The knowledge base is not reachable right now. Please try again in a few minutes.",
    "budget_exceeded": "You have reached today's limit for AI answers. It resets within 24 hours.",
}
# While an answer is written, the RAG service calls back for the safety check. If chats held every
# thread, those calls would wait for the chats and the chats for the calls, until they timed out.
_CHAT_SLOTS = threading.BoundedSemaphore(settings.CHAT_STREAMS_PER_PROCESS)

_DEFAULT_ERROR = "Something went wrong while answering. Please try again."


class _RagError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def turn_cautions(user_message: str, answer: str, medications: list[str]) -> dict:
    """Interaction cautions for the herbs in this turn; a lookup failure never breaks the answer."""
    from apps.guardrails.cautions import GENERAL_NOTE, cautions_for

    try:
        return cautions_for(f"{user_message}\n{answer}", medications)
    except Exception:
        logger.exception("Cautions lookup failed")
        return {"herbs": [], "items": [], "general": GENERAL_NOTE, "note": ""}


class _Turn:
    """What has been received for one answer so far."""

    def __init__(self):
        self.parts: list[str] = []
        self.citations: list = []
        self.guardrail = None
        self.context_chip = None
        self.clarifying_question = None
        self.low_confidence = False
        self.blocked = False
        self.reason = ""
        self.model = ""
        self.tokens = 0

    @property
    def answer(self) -> str:
        return "".join(self.parts)

    @property
    def block_reason(self) -> str:
        # reason_code is also set on normal turns (greeting, empty_kb); only `blocked` means refused.
        return (self.reason or (self.guardrail or {}).get("reason_code", "")) if self.blocked else ""

    def save(self, conversation, *, cautions=None, interrupted=False):
        from .models import Message

        message = Message.objects.create(
            conversation=conversation,
            role="assistant",
            content=self.answer or self.clarifying_question or None,
            source_citations=self.citations,
            cautions=cautions or {},
            llm_model=self.model,
            tokens=self.tokens,
            block_reason=self.block_reason[:48],
            low_confidence=self.low_confidence,
            interrupted=interrupted,
        )
        conversation.save(update_fields=["updated_at"])
        return message


def _event_stream_response(events) -> StreamingHttpResponse:
    return StreamingHttpResponse(
        events,
        content_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def stream_triage(conversation, user_message, result):
    """The fixed reply for an emergency, self-harm or stopping medicine (guardrails/triage.py)."""
    from apps.interactions_log.models import GuardrailDecision

    turn = _Turn()
    turn.parts, turn.blocked, turn.reason, turn.model = [result.message], True, result.kind, "safety-rules"
    turn.guardrail = {"decision": "block", "severity": "severe", "reason_code": result.kind, "source": "triage",
                      "matches": []}
    message = turn.save(conversation)
    EMERGENCIES.labels(result.kind).inc()
    CHAT_TURNS.labels("triage").inc()
    try:
        GuardrailDecision.objects.create(
            user=conversation.user, conversation=conversation, message=user_message, severity="severe",
            decision="block", reason_code=result.kind, engine_version="triage-1",
        )
    except Exception:
        logger.exception("Failed to write the triage audit row")
    return _event_stream_response(
        iter(
            [
                sse("guardrail", turn.guardrail),
                sse("token", {"delta": result.message}),
                sse("done", _done_payload(turn, message, conversation)),
            ]
        )
    )


def _done_payload(turn: _Turn, message, conversation) -> dict:
    payload = {
        "message_id": str(message.id),
        "session_id": str(conversation.id),
        "tokens": turn.tokens,
        "model": turn.model,
        "blocked": turn.blocked,
    }
    optional = {
        "reason_code": turn.block_reason,
        "low_confidence": turn.low_confidence,
        "guardrail": turn.guardrail,
        "context_chip": turn.context_chip,
        "clarifying_question": turn.clarifying_question,
        "cautions": message.cautions,
    }
    return payload | {k: v for k, v in optional.items() if v}


def _relay(resp, turn: _Turn):
    """Forward RAG events to the client and record them. Raises _RagError unless the RAG service said "done"."""
    for line in resp.iter_lines():
        if not line.startswith("data:"):
            continue
        try:
            event = json.loads(line[5:].strip())
        except json.JSONDecodeError:
            continue
        etype = event.get("type")
        if etype == "token":
            turn.parts.append(event["delta"])
            yield sse("token", {"delta": event["delta"]})
        elif etype == "guardrail":
            turn.guardrail = event
            yield sse("guardrail", event)
        elif etype == "citation":
            turn.citations = event.get("sources", [])
            yield sse("citation", event)
        elif etype == "context_chip":
            turn.context_chip = event.get("chip", "")
            yield sse("context_chip", event)
        elif etype == "low_confidence":
            turn.low_confidence = True
            yield sse("low_confidence", event)
        elif etype == "clarifying_question":
            turn.clarifying_question = event.get("question", "")
            yield sse("clarifying_question", event)
        elif etype == "done":
            turn.model = event.get("model", "")
            turn.tokens = event.get("tokens", 0)
            turn.blocked = bool(event.get("blocked"))
            turn.reason = event.get("reason_code", "") or ""
            turn.low_confidence = turn.low_confidence or bool(event.get("low_confidence"))
            return
        elif etype == "error":
            logger.warning("RAG error %s: %s", event.get("code"), event.get("message"))
            raise _RagError(event.get("code", "rag_error"))
    raise _RagError("answer_incomplete")


def stream_chat(user_id, user_message, context_bundle, conversation, correlation_id, user_message_id=None):
    """Returns a StreamingHttpResponse that proxies the RAG stream."""

    def event_stream():
        turn = _Turn()
        started = time.monotonic()
        outcome = "error"
        finished = False
        payload = {
            "message": user_message,
            "session_id": str(conversation.id),
            "message_id": str(user_message_id) if user_message_id else None,
            "user_ref": user_reference(user_id),
            "context": context_bundle,
        }
        has_slot = _CHAT_SLOTS.acquire(blocking=False)
        try:
            if not has_slot:
                outcome = "busy"
                raise _RagError("busy")
            if not connection.in_atomic_block:
                connection.close()  # an answer can take a minute; don't keep a database connection for it
            with httpx.stream(
                "POST",
                f"{settings.RAG_SERVICE_URL}/api/v1/chat",
                json=payload,
                headers={"X-RAG-Admin-Token": settings.RAG_ADMIN_TOKEN, "X-Correlation-ID": correlation_id},
                timeout=httpx.Timeout(90.0, connect=10.0),
            ) as resp:
                if resp.status_code != 200:
                    logger.error("RAG service returned %s", resp.status_code)
                    raise _RagError("rag_unavailable")
                yield from _relay(resp, turn)
            answered = turn.answer and not turn.blocked and not turn.clarifying_question
            cautions = {}
            if answered and turn.reason not in _NO_CAUTIONS_REASONS:
                own_medicines = [
                    *(context_bundle.get("medications") or []),
                    *(context_bundle.get("mentioned_medications") or []),
                ]
                cautions = turn_cautions(user_message, turn.answer, own_medicines)
            message = turn.save(conversation, cautions=cautions)
            finished = True
            outcome = "blocked" if turn.blocked else "low_confidence" if turn.low_confidence else "answered"
            yield sse("done", _done_payload(turn, message, conversation))
        except _RagError as exc:
            code = "answer_incomplete" if turn.answer else exc.code
            yield sse("error", {"code": code, "message": _ERROR_MESSAGES.get(code, _DEFAULT_ERROR)})
        except httpx.HTTPError as exc:
            logger.warning("RAG stream failed: %s", type(exc).__name__)
            code = "answer_incomplete" if turn.answer else "rag_unavailable"
            message = _ERROR_MESSAGES.get(code, "Could not reach the answer engine. Please try again.")
            yield sse("error", {"code": code, "message": message})
        except GeneratorExit:
            outcome = "client_left"
            raise
        except Exception:
            logger.exception("Unexpected chat stream error")
            yield sse("error", {"code": "internal", "message": _DEFAULT_ERROR})
        finally:
            if has_slot:
                _CHAT_SLOTS.release()
            CHAT_TURNS.labels(outcome).inc()
            CHAT_SECONDS.observe(time.monotonic() - started)
            # Whatever the user already read must reopen marked as unfinished, not vanish or look complete.
            if turn.answer and not finished:
                try:
                    turn.save(conversation, interrupted=True)
                except Exception:
                    logger.exception("Could not save an interrupted answer")

    return _event_stream_response(event_stream())


def user_reference(user_id) -> str:
    """A stable pseudonym for the RAG service's daily budget, so it never holds our user ids."""
    return salted_hmac("rag-budget", str(user_id)).hexdigest()[:32]
