import re
import time

from apps.core.logging import correlation_id
from apps.core.metrics import REQUEST_SECONDS, REQUESTS
from apps.core.utils import make_correlation_id

# The id is echoed in a header and written to every log line, so only accept a harmless shape.
_VALID_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


def request_correlation_id(request):
    """Read the correlation id attached by the middleware (safe for any request)."""
    return getattr(request, "correlation_id", None) or make_correlation_id()


class RequestContextMiddleware:
    """Attach a correlation_id to every request for end-to-end tracing, and count the request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.monotonic()
        incoming = request.headers.get("X-Correlation-ID", "")
        request.correlation_id = incoming if _VALID_ID.fullmatch(incoming) else make_correlation_id()
        # Not reset afterwards: a streamed chat answer logs after this returns. The next request overwrites it.
        correlation_id.set(request.correlation_id)
        response = self.get_response(request)
        response["X-Correlation-ID"] = request.correlation_id
        match = getattr(request, "resolver_match", None)
        route = (match.route if match else "") or "unmatched"
        REQUESTS.labels(request.method, route, response.status_code).inc()
        REQUEST_SECONDS.labels(route).observe(time.monotonic() - started)
        return response
