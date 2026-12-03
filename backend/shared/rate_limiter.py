from collections.abc import Callable

from fastapi import HTTPException, Request
from limits import parse as parse_rate_limit
from slowapi import Limiter
from slowapi.util import get_remote_address


def get_client_ip(request: Request) -> str:
    """Return the client IP address, preferring the first X-Forwarded-For hop."""
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        first_ip = forwarded_for.split(",")[0].strip()
        if first_ip:
            return first_ip

    return get_remote_address(request)


limiter = Limiter(key_func=get_client_ip)


def rate_limit_dependency(limit_rule: str, scope: str | None = None) -> Callable[[Request], None]:
    """Build a FastAPI dependency that enforces a rate limit per scope and client IP."""
    parsed_limit = parse_rate_limit(limit_rule)

    def check_rate_limit(request: Request) -> None:
        """Reject requests exceeding the configured rate limit with HTTP 429."""
        resolved_scope = scope or request.url.path
        bucket_key = f"{resolved_scope}:{get_client_ip(request)}"
        if not limiter.limiter.hit(parsed_limit, bucket_key):
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded ({limit_rule}). Please try again later.",
            )

    return check_rate_limit
