"""Prometheus metrics. Labels never carry user ids, questions, herbs or medicines."""

import os

from django.http import HttpResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    multiprocess,
)

REQUESTS = Counter("vedamind_http_requests_total", "HTTP requests", ["method", "route", "status"])
REQUEST_SECONDS = Histogram(
    "vedamind_http_request_seconds", "Time to response headers", ["route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
GUARDRAIL_DECISIONS = Counter("vedamind_guardrail_decisions_total", "Safety decisions", ["decision", "reason"])
EMERGENCIES = Counter("vedamind_emergency_responses_total", "Chat turns answered with the emergency message", ["kind"])
CHAT_TURNS = Counter("vedamind_chat_turns_total", "Finished chat turns", ["outcome"])
CHAT_SECONDS = Histogram(
    "vedamind_chat_turn_seconds", "Whole chat turn", buckets=(0.5, 1, 2, 4, 8, 15, 30, 60, 120)
)
WEATHER = Counter("vedamind_weather_lookups_total", "Weather lookups by result", ["result"])
DEPENDENCY_UP = Gauge(
    "vedamind_dependency_up", "1 when the dependency answered the last health check", ["name"],
    multiprocess_mode="mostrecent",
)


def metrics_view(_request):
    from .middleware.health_check import check_dependencies

    check_dependencies()  # otherwise vedamind_dependency_up would show the last time someone opened /healthz
    registry = REGISTRY
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):  # several gunicorn workers: add their counters up
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
    return HttpResponse(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)
