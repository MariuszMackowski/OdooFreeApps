"""Shared helpers for xpt_pl_partners service clients."""

_HTTP_HINTS = {
    429: "Too many requests — wait before retrying.",
    500: "Server error — try again later.",
    502: "Service temporarily unavailable — try again later.",
    503: "Service temporarily unavailable — try again later.",
    504: "Gateway timeout — try again later.",
}


def http_error_msg(service: str, status_code: int) -> str:
    """Return a human-readable error message for an unexpected HTTP status code."""
    base = f"{service} API returned HTTP {status_code}."
    hint = _HTTP_HINTS.get(status_code, "")
    return f"{base} {hint}" if hint else base
