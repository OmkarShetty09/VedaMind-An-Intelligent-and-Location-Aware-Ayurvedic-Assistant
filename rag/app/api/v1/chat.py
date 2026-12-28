import logging

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core import orchestrator
from app.core.errors import PipelineError
from app.llm import streaming
from app.metrics import ANSWERS

logger = logging.getLogger("rag.api.chat")

router = APIRouter()


class ChatRequest(BaseModel):
    message: str = Field(max_length=8000)
    session_id: str | None = None
    message_id: str | None = None
    user_ref: str = Field(default="", max_length=64)  # pseudonym, for the daily token budget
    context: dict = {}


@router.post("/chat")
def chat(payload: ChatRequest, request: Request):
    """POST /chat -> SSE stream. Called by Django (admin-token protected)."""

    def gen():
        try:
            yield from orchestrator.run(
                payload.message,
                payload.context,
                conversation_id=payload.session_id,
                message_id=payload.message_id,
                user_ref=payload.user_ref,
            )
        except PipelineError as exc:
            ANSWERS.labels("error").inc()
            logger.error("Chat failed (%s): %s", exc.code, exc.message)
            yield streaming.error_event(exc.code, "The request could not be completed.")
        except Exception:
            ANSWERS.labels("error").inc()
            logger.exception("Unhandled pipeline error")
            yield streaming.error_event("internal", "The request could not be completed.")

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )