"""SlowAPI rate limiter keyed by an API-key digest or client IP."""
import hashlib

from slowapi import Limiter
from slowapi.util import get_remote_address


def rate_limit_identity(request) -> str:
    api_key = request.headers.get("x-api-key", "").strip()
    if api_key:
        digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
        return f"api-key:{digest}"
    return get_remote_address(request) or "unknown"


limiter = Limiter(key_func=rate_limit_identity, default_limits=[])
