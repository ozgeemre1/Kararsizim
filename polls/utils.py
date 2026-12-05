import hashlib
import unicodedata

from django.conf import settings
from django.core.cache import cache


def get_client_ip(request):
    if settings.TRUST_VERCEL_IP_HEADERS:
        forwarded_for = request.META.get("HTTP_X_VERCEL_FORWARDED_FOR", "")
    else:
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")

    if forwarded_for:
        first_ip = forwarded_for.split(",", 1)[0].strip()
        if first_ip:
            return first_ip
    return request.META.get("REMOTE_ADDR", "") or "unknown"


def ip_rate_limit_key(group, request):
    return get_client_ip(request)


def user_or_ip_rate_limit_key(group, request):
    if request.user.is_authenticated:
        return f"user:{request.user.pk}"
    return f"ip:{get_client_ip(request)}"


def login_failure_cache_key(request, username):
    normalized_username = unicodedata.normalize("NFKC", str(username).strip())[:150]
    if not normalized_username:
        return None

    identity = f"{normalized_username}\0{get_client_ip(request)}"
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return f"auth:login-failures:{digest}"


def login_failure_limit_reached(request, username):
    key = login_failure_cache_key(request, username)
    return bool(key and cache.get(key, 0) >= settings.LOGIN_FAILURE_LIMIT)


def record_login_failure(request, username):
    key = login_failure_cache_key(request, username)
    if not key:
        return

    timeout = settings.LOGIN_FAILURE_WINDOW_SECONDS
    if not cache.add(key, 1, timeout=timeout):
        try:
            cache.incr(key)
        except ValueError:
            cache.add(key, 1, timeout=timeout)
        else:
            cache.touch(key, timeout=timeout)


def clear_login_failures(request, username):
    key = login_failure_cache_key(request, username)
    if key:
        cache.delete(key)
