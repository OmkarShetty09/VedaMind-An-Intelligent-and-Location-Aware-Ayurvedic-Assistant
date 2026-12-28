"""Client to the Django rules engine (the binding safety check).

Called BEFORE generation on every chat request. Any transport/parse failure
maps to fail-closed (NEEDS_REVIEW), never to PASS.
"""

import logging

import httpx

from app.config import get_settings

from .decision import GuardrailResult

logger = logging.getLogger("rag.guardrails.rules")


def check(
    text: str,
    context: dict,
    conversation_id: str | None = None,
    message_id: str | None = None,
    *,
    text_is_answer: bool = False,
) -> GuardrailResult:
    """Check `text` against the user's medicines.

    `text_is_answer` is for assistant answers: the medicine names in an answer are its own
    warnings, not medicines the user takes, so only the declared ones count.
    """
    settings = get_settings()
    payload = {
        # Over-long text is rejected by the backend (fail closed), never cut: a cut could hide a herb.
        "text": text,
        "context": {
            "conditions": context.get("conditions", []),
            "medications": context.get("medications", []),
            # Medicines the user named earlier in this conversation; without them a "I take
            # warfarin" two turns ago is invisible to the check on the current question.
            "mentioned_medications": context.get("mentioned_medications", []),
            "pregnancy": bool(context.get("pregnancy")),
            "pediatric": bool(context.get("pediatric")),
            "renal": bool(context.get("renal")),
        },
    }
    if text_is_answer:
        payload["text_is_answer"] = True
    if conversation_id:
        payload["conversation_id"] = conversation_id
    if message_id:
        payload["message_id"] = message_id
    try:
        resp = httpx.post(
            settings.backend_guardrail_url,
            json=payload,
            headers={"X-RAG-Admin-Token": settings.rag_admin_token},
            timeout=settings.guardrail_timeout_seconds,
        )
        resp.raise_for_status()
        data = resp.json()
        return GuardrailResult(
            decision=data.get("decision", "needs_review"),
            severity=data.get("severity", "unknown"),
            reason_code=data.get("reason_code", "unknown"),
            matches=data.get("matches", []),
            entities=data.get("entities") or {},
        )
    except (httpx.HTTPError, ValueError) as exc:
        # Fail closed: rules engine unreachable must never mean "safe".
        # The reason goes to the log only: this result is sent on to the user.
        logger.error("Safety check unreachable: %s", exc)
        return GuardrailResult.fail_closed("unreachable")