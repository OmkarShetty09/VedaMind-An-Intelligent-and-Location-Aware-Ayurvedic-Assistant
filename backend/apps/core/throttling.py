import hashlib

from django.conf import settings
from django.utils.crypto import constant_time_compare
from rest_framework.throttling import AnonRateThrottle as DRFAnonRateThrottle
from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle


def is_rag_service(request) -> bool:
    """The internal RAG service authenticates with X-RAG-Admin-Token, not a JWT."""
    token = request.headers.get("X-RAG-Admin-Token")
    return bool(token) and constant_time_compare(token, settings.RAG_ADMIN_TOKEN)


class AnonRateThrottle(DRFAnonRateThrottle):
    scope = "anon"

    def allow_request(self, request, view):
        # Service-to-service calls would otherwise share one anonymous bucket for all users.
        if is_rag_service(request):
            return True
        return super().allow_request(request, view)


class AuthedRateThrottle(UserRateThrottle):
    scope = "authed"


class ChatRateThrottle(UserRateThrottle):
    scope = "chat"


class GuardrailRateThrottle(UserRateThrottle):
    scope = "guardrail"

    def allow_request(self, request, view):
        if is_rag_service(request):
            return True
        return super().allow_request(request, view)


class LoginIPThrottle(SimpleRateThrottle):
    """Sign-in attempts per address: one machine guessing for many accounts."""

    scope = "login_ip"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class LoginAccountThrottle(SimpleRateThrottle):
    """Sign-in attempts per account: many machines guessing for one account."""

    scope = "login_account"

    def get_cache_key(self, request, view):
        email = str(request.data.get("email", "")).strip().lower()
        if not email:
            return None
        # Hashed, so no address book of our users builds up in Redis.
        ident = hashlib.sha256(email.encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": ident}


class RegisterThrottle(LoginIPThrottle):
    scope = "register"
