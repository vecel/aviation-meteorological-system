from typing import Any, Optional

__all__ = [
    "extract_rate_limit_headers",
    "AccessDeniedError",
    "MissingRequiredParameterError",
    "SensorDataError",
    "NoRequestsError",
]


class SensorDataError(Exception):
    """Base exception for errors raised while fetching or processing OpenAQ sensor data."""

    def __init__(
        self,
        message: str,
        *,
        requests_left: Optional[int] = None,
        reset_time: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.requests_left = requests_left
        self.reset_time = reset_time


class AccessDeniedError(SensorDataError):
    """Raised when access to the OpenAQ API or requested sensor is denied or unauthorized."""


class MissingRequiredParameterError(SensorDataError):
    """Raised when one or more required parameters are missing or invalid."""


class NoRequestsError(SensorDataError):
    """Raised when the API rate limit is exhausted and no requests remain."""


def extract_rate_limit_headers(
    response: Any,
    default_reset_time: int = 60,
) -> tuple[Optional[int], int]:
    """Safely extract remaining request count and reset time from a response object."""
    headers = getattr(response, "headers", None)
    if headers is None:
        return None, default_reset_time

    raw_remaining = getattr(headers, "x_ratelimit_remaining", None)
    if raw_remaining is None and isinstance(headers, dict):
        raw_remaining = headers.get("x-ratelimit-remaining") or headers.get(
            "X-RateLimit-Remaining"
        )

    raw_reset = getattr(headers, "x_ratelimit_reset", None)
    if raw_reset is None and isinstance(headers, dict):
        raw_reset = headers.get("x-ratelimit-reset") or headers.get(
            "X-RateLimit-Reset"
        )

    try:
        requests_left = int(raw_remaining) if raw_remaining is not None else None
    except (TypeError, ValueError):
        requests_left = None

    try:
        reset_time = int(raw_reset) if raw_reset is not None else default_reset_time
    except (TypeError, ValueError):
        reset_time = default_reset_time

    return requests_left, reset_time