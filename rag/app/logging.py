import logging
import re
import sys
from contextvars import ContextVar

from pythonjsonlogger.json import JsonFormatter

correlation_id: ContextVar[str] = ContextVar("correlation_id", default="")
_VALID_ID = re.compile(r"[A-Za-z0-9-]{1,64}")


def clean_correlation_id(value: str | None) -> str:
    """The caller's id if it looks like one, so a header cannot write arbitrary text into the logs."""
    return value if value and _VALID_ID.fullmatch(value) else ""


class _CorrelationFilter(logging.Filter):
    def filter(self, record):
        record.correlation_id = correlation_id.get()
        return True


def setup_logging():
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter("%(asctime)s %(levelname)s %(name)s %(correlation_id)s %(message)s"))
    handler.addFilter(_CorrelationFilter())
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.handlers = [handler]
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


setup_logging()
