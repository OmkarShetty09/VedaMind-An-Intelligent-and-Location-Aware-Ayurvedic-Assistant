"""Regression tests for the security and availability fixes in core."""

import json
import os
import secrets
import subprocess
import sys

import pytest
from django.conf import settings
from django.core.cache import caches
from django.test import override_settings
from rest_framework.test import APIClient, APIRequestFactory

from apps.core.throttling import AnonRateThrottle
from apps.users.models import User

pytestmark = pytest.mark.django_db
DEAD_REDIS = {
    "default": {"BACKEND": "apps.core.cache.ResilientRedisCache", "LOCATION": "redis://127.0.0.1:1/0", "TIMEOUT": 60}
}


@pytest.fixture
def dead_redis():
    from apps.core.cache import ResilientRedisCache

    with override_settings(CACHES=DEAD_REDIS):
        ResilientRedisCache._retry_at = 0.0
        yield caches["default"]
    ResilientRedisCache._retry_at = 0.0


def test_cache_keeps_working_without_redis(dead_redis):
    dead_redis.set("k", 1, 30)
    assert dead_redis.get("k") == 1
    assert dead_redis.incr("k") == 2
    dead_redis.delete("k")
    assert dead_redis.get("k") is None


def test_sign_in_works_without_redis(dead_redis):
    User.objects.create_user(email="r@example.com", name="R", password="Sup3r-Secret-pass!")
    body = {"email": "r@example.com", "password": "Sup3r-Secret-pass!"}
    assert APIClient().post("/api/v1/auth/login", body, format="json").status_code == 200


def test_a_forged_forwarding_header_does_not_change_the_client_address():
    throttle = AnonRateThrottle()
    request = APIRequestFactory().get("/", REMOTE_ADDR="10.0.0.1", HTTP_X_FORWARDED_FOR="1.2.3.4")
    with override_settings(REST_FRAMEWORK={**settings.REST_FRAMEWORK, "NUM_PROXIES": 0}):
        assert throttle.get_ident(request) == "10.0.0.1"
    # Behind our one proxy, only the address the proxy itself appended counts.
    request = APIRequestFactory().get("/", REMOTE_ADDR="10.0.0.9", HTTP_X_FORWARDED_FOR="1.2.3.4, 203.0.113.7")
    with override_settings(REST_FRAMEWORK={**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}):
        assert throttle.get_ident(request) == "203.0.113.7"


def test_health_separates_down_from_degraded(monkeypatch):
    for name in ("_redis_ok", "_rag_ok"):
        monkeypatch.setattr(f"apps.core.middleware.health_check.{name}", lambda: False)
    response = APIClient().get("/healthz")
    assert (response.status_code, response.json()["status"]) == (200, "degraded")
    monkeypatch.setattr("apps.core.middleware.health_check._database_ok", lambda: False)
    assert APIClient().get("/healthz").status_code == 503
    assert APIClient().get("/livez").status_code == 200


def test_metrics_expose_counts_but_nothing_about_users():
    User.objects.create_user(email="metrics@example.com", name="M", password="x")
    APIClient().get("/healthz")
    body = APIClient().get("/metrics").content.decode()
    assert "vedamind_http_requests_total" in body and "vedamind_dependency_up" in body
    assert "metrics@example.com" not in body


def test_production_settings_accept_the_internal_host_and_pass_the_deploy_check():
    env = os.environ | {
        "DJANGO_SETTINGS_MODULE": "config.settings.prod",
        "DJANGO_SECRET_KEY": secrets.token_hex(40), "RAG_ADMIN_TOKEN": secrets.token_hex(32),
        "JWT_SIGNING_KEY": secrets.token_hex(40),
        "ALLOWED_HOSTS": "vedamind.example,backend", "CSRF_TRUSTED_ORIGINS": "https://vedamind.example",
        "CORS_ALLOWED_ORIGINS": "https://vedamind.example",
    }
    script = (
        "import django,json;django.setup();from django.conf import settings as s;from django.test import Client;"
        "from django.core.management import call_command;call_command('check',deploy=True,fail_level='WARNING');"
        "print(json.dumps([Client().get('/livez',HTTP_HOST=h).status_code for h in"
        " ('backend:8000','vedamind.example','evil.example')]+[s.DEBUG,s.SESSION_COOKIE_SECURE]))"
    )
    done = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr[-2000:]
    assert json.loads(done.stdout.splitlines()[-1]) == [200, 200, 400, False, True]
