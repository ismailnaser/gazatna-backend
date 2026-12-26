from django.core.cache import caches
from rest_framework.throttling import SimpleRateThrottle

import logging

logger = logging.getLogger(__name__)


def get_client_ip(request) -> str:
    """Nearest proxy hop (right-most X-Forwarded-For) so a client cannot
    rotate spoofed prefixes to bypass limits."""
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        hops = [part.strip() for part in xff.split(",") if part.strip()]
        if hops:
            return hops[-1]
    return request.META.get("REMOTE_ADDR") or "0.0.0.0"


class _ThrottleCacheMixin:
    """Resolve the durable throttle cache at request time (not import time)."""

    cache_name = "throttle"

    def __init__(self):
        super().__init__()
        try:
            self.cache = caches[self.cache_name]
        except Exception:
            # Tests / emergency overrides that only define "default".
            self.cache = caches["default"]

    def get_ident(self, request):
        return get_client_ip(request)

    def allow_request(self, request, view):
        try:
            return super().allow_request(request, view)
        except Exception:
            # Fail closed when the throttle store is unavailable.
            logger.exception("throttle cache unavailable; denying request")
            return False


class LoginRateThrottle(_ThrottleCacheMixin, SimpleRateThrottle):
    """Login attempts use a dedicated durable cache (DB or Redis).

    Subclasses SimpleRateThrottle (not AnonRateThrottle) so authenticated
    requests are throttled too — otherwise a student token bypasses the limit.
    Keyed per client IP + username.
    """

    scope = "login"

    def get_cache_key(self, request, view):
        if request.method != "POST":
            return None
        try:
            username = str(request.data.get("username", "")).strip().lower()
        except Exception:
            username = ""
        return self.cache_format % {
            "scope": self.scope,
            "ident": f"{self.get_ident(request)}:{username}",
        }


class LoginHourlyRateThrottle(_ThrottleCacheMixin, SimpleRateThrottle):
    """Secondary brake against slow distributed brute-force (per client IP)."""

    scope = "login_hourly"

    def get_cache_key(self, request, view):
        if request.method != "POST":
            return None
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class PublicPostRateThrottle(_ThrottleCacheMixin, SimpleRateThrottle):
    scope = "public_post"
