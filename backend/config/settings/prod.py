from ._checks import require_strong_secrets
from .base import *  # noqa: F403
from .base import RAG_ADMIN_TOKEN, SECRET_KEY, SIMPLE_JWT, env

DEBUG = False
# No default domains: a deployment must say where it is served from.
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS")
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS")

# TLS ends at the edge nginx, which redirects http and sends HSTS. Django itself must keep answering plain http
# on the internal network (the RAG service calls the safety check there), so it neither redirects nor sends HSTS.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
REFRESH_COOKIE_SECURE = True
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=CORS_ALLOWED_ORIGINS)
LOGGING["root"]["level"] = "INFO"  # noqa: F405

require_strong_secrets(
    DJANGO_SECRET_KEY=SECRET_KEY, JWT_SIGNING_KEY=SIMPLE_JWT["SIGNING_KEY"], RAG_ADMIN_TOKEN=RAG_ADMIN_TOKEN
)
