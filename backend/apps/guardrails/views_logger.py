"""Append-only audit write for every guardrail decision (liability spine)."""

import logging

from apps.core.metrics import GUARDRAIL_DECISIONS

from .severity import Severity

logger = logging.getLogger("apps.interactions_log")


def log_decision(request, herbs, drugs, ambiguous, result):
    GUARDRAIL_DECISIONS.labels(result.overall, result.reason_code).inc()
    try:
        from apps.interactions_log.models import GuardrailDecision

        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_anonymous", False):
            user = None
        conversation = getattr(request, "conversation", None)
        if user is None and conversation is not None:
            user = conversation.user  # the RAG service calls without a user of its own
        GuardrailDecision.objects.create(
            user=user,
            conversation=conversation,
            message=getattr(request, "message", None),
            entities={"herbs": herbs, "drugs": drugs, "ambiguous": ambiguous},
            matched_rules=[m.pair for m in result.matches],
            severity=max((m.severity for m in result.matches), key=lambda s: Severity[s.upper()], default="none"),
            decision=result.overall,
            reason_code=result.reason_code,
            engine_version=result.engine_version,
        )
    except Exception:
        logger.exception("Failed to write guardrail audit row (audit must not break the request).")
