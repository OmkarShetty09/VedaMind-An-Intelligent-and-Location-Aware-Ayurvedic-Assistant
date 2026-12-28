"""Prometheus metrics. Labels never hold user text or ids."""

from prometheus_client import Counter, Gauge, Histogram

STEP_SECONDS = Histogram(
    "vedamind_rag_step_seconds", "Time per pipeline step", ["step"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 15, 30, 60),
)
ANSWERS = Counter("vedamind_rag_answers_total", "Finished chat requests", ["outcome"])
TOKENS = Counter("vedamind_llm_tokens_total", "Tokens used, for cost", ["model", "kind"])
PROVIDER_FAILURES = Counter("vedamind_llm_provider_failures_total", "Failed provider calls", ["provider"])
OUTPUT_EDITS = Counter("vedamind_rag_output_edits_total", "Unsafe or false parts removed from answers", ["kind"])
CHUNKS = Gauge("vedamind_rag_chunks", "Passages in the knowledge base")
