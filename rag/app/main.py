from contextlib import asynccontextmanager

import anyio.to_thread
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.api.v1.router import router as v1_router
from app.config import get_settings
from app.logging import clean_correlation_id, correlation_id
from app.metrics import CHUNKS

settings = get_settings()
_public_docs = settings.env == "dev"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Each answer being written uses one thread. The default of 40 is less than the backend sends
    # (3 web processes x 24 answers); an idle thread costs next to nothing.
    anyio.to_thread.current_default_thread_limiter().total_tokens = 100
    yield


app = FastAPI(
    title="VedaMind RAG",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _public_docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if _public_docs else None,
)

# Internal-only service; CORS is disabled in prod.
if settings.env == "dev":
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def correlation_middleware(request: Request, call_next):
    request.state.correlation_id = clean_correlation_id(request.headers.get("X-Correlation-ID"))
    correlation_id.set(request.state.correlation_id)
    response: Response = await call_next(request)
    response.headers["X-Correlation-ID"] = request.state.correlation_id
    return response


app.include_router(v1_router, prefix="/api/v1")


@app.get("/healthz", tags=["ops"])
def healthz():
    """The process answers. Used to decide on a restart, so it checks nothing else."""
    return {"status": "ok", "store": settings.vector_store, "env": settings.env}


@app.get("/readyz", tags=["ops"])
def readyz(response: Response):
    """Ready to answer: the store is reachable and has passages in it."""
    chunks = _chunk_count()
    if not chunks:
        response.status_code = 503
    return {"status": "ok" if chunks else "unavailable", "knowledge_base": chunks or 0, "store": chunks is not None}


@app.get("/metrics", tags=["ops"], include_in_schema=False)
def metrics():
    _chunk_count()
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


def _chunk_count() -> int | None:
    from app.retrieval.deps_store import get_store

    try:
        count = get_store().count_chunks()
    except Exception:  # noqa: BLE001 - a probe reports trouble, it does not raise it
        count = None
    CHUNKS.set(count or 0)
    return count
