import httpx
import redis
from django.conf import settings
from django.db import connection
from django.http import JsonResponse

from apps.core.metrics import DEPENDENCY_UP


def livez(_request):
    """The process answers. Used to decide on a restart, so it checks nothing else."""
    return JsonResponse({"status": "ok"})


def healthz(_request):
    """Readiness: 503 only when the backend cannot serve at all, i.e. without its database.

    Redis has an in-process fallback, and accounts, quiz and routine work without the RAG service,
    so those two report "degraded" but keep the backend in service.
    """
    checks = check_dependencies()
    status = "ok" if all(checks.values()) else "degraded" if checks["database"] else "unavailable"
    return JsonResponse({"status": status, "checks": checks}, status=200 if checks["database"] else 503)


def check_dependencies() -> dict[str, bool]:
    checks = {"database": _database_ok(), "redis": _redis_ok(), "rag": _rag_ok()}
    for name, ok in checks.items():
        DEPENDENCY_UP.labels(name).set(int(ok))
    return checks


def _database_ok() -> bool:
    try:
        # A query, not ensure_connection(): a pooled connection can be open here and dead on the server.
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return True
    except Exception:
        connection.close()
        return False


def _redis_ok() -> bool:
    try:
        with redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1) as client:
            return bool(client.ping())
    except redis.RedisError:
        return False


def _rag_ok() -> bool:
    try:
        return httpx.get(f"{settings.RAG_SERVICE_URL}/readyz", timeout=2.0).status_code == 200
    except httpx.HTTPError:
        return False
