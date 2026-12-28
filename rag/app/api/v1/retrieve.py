from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.config import get_settings
from app.retrieval.deps_store import get_store
from app.retrieval.hybrid import retrieve as search
from app.retrieval.relevance import coverage

router = APIRouter()


class RetrieveRequest(BaseModel):
    query: str = Field(max_length=8000)
    top_k: int | None = Field(default=None, ge=1, le=50)


@router.post("/retrieve")
def retrieve(payload: RetrieveRequest):
    """Debug endpoint: the raw passages and scores for a question."""
    passages = search(payload.query)
    return {
        "word_coverage": round(coverage(payload.query, passages, get_store()), 3),
        "passages": [
            {
                "id": p.chunk_id,
                "text": p.text[:500],
                "metadata": p.metadata,
                "score": round(p.score, 4),
                "similarity": p.similarity and round(p.similarity, 4),
            }
            for p in passages[: payload.top_k or get_settings().retrieval_top_k]
        ],
    }
