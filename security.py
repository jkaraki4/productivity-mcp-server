"""
security.py

The two best practices for this assignment:

1. Rate Limiting -- a simple in-process sliding-window limiter guarding
   send_task_reminder_email, so a buggy/malicious client can't turn this
   server into a mail-bombing tool.

2. Error Disclosure -- a decorator that catches ANY exception a tool
   raises, logs the full exception (with traceback) to a local log file
   for the developer, and returns a short, generic, non-identifying
   message to the MCP client. This is the exploit target in
   exploits/exploit_error_disclosure.py: a naive handler that echoes
   error details would leak the SMTP host/user; the sanitized response
   returned over MCP never does.

Sources:
  - Sliding-window rate limiting is a well-known algorithm (implemented
    here from scratch, not copied); background:
      https://en.wikipedia.org/wiki/Rate_limiting
  - Decorator factory + functools.wraps, per the Python docs:
      https://docs.python.org/3/library/functools.html#functools.wraps
  - logging.FileHandler / logger.exception, per the Python docs:
      https://docs.python.org/3/library/logging.html
  - Motivation for sanitizing errors: OWASP Improper Error Handling:
      https://owasp.org/www-community/Improper_Error_Handling
AI assistance: this file was drafted with help from Claude (Anthropic)
in a Claude Cowork session, then reviewed, run, and tested by Jad Karaki.
"""
from __future__ import annotations

import functools
import logging
import time
from collections import defaultdict
from pathlib import Path
from threading import Lock

LOG_PATH = Path(__file__).parent / "logs" / "server.log"
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger("productivity_mcp_server")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.FileHandler(LOG_PATH)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(handler)


class RateLimitExceeded(Exception):
    """Raised when a caller exceeds the allowed call rate for a tool."""


class RateLimiter:
    """Sliding-window rate limiter, keyed by an arbitrary string (usually
    the tool name). Not distributed / not persisted across restarts --
    sufficient for a single local MCP server process."""

    def __init__(self, max_calls: int, window_seconds: float) -> None:
        self.max_calls = max_calls
        self.window_seconds = window_seconds
        self._calls: dict[str, list[float]] = defaultdict(list)
        self._lock = Lock()

    def check(self, key: str) -> None:
        """Raise RateLimitExceeded if `key` has exceeded its budget;
        otherwise record this call and return normally."""
        now = time.monotonic()
        with self._lock:
            window_start = now - self.window_seconds
            recent = [t for t in self._calls[key] if t >= window_start]
            if len(recent) >= self.max_calls:
                retry_after = self.window_seconds - (now - recent[0])
                raise RateLimitExceeded(
                    f"Rate limit exceeded for '{key}': max {self.max_calls} calls "
                    f"per {int(self.window_seconds)}s. Try again in "
                    f"{max(retry_after, 0):.0f}s."
                )
            recent.append(now)
            self._calls[key] = recent


def safe_tool(generic_message: str, expected: tuple[type[Exception], ...] = ()):
    """Decorator for @mcp.tool() functions. Catches every exception,
    logs the real one (with traceback) server-side only, and returns a
    generic error dict to the MCP client instead of letting the raw
    exception (and anything it contains -- SMTP host, file paths,
    internal state) propagate back to the caller.

    `expected` lists exception types whose message IS safe to return
    verbatim -- e.g. RateLimitExceeded ("you're calling this too fast")
    or a tool's own input-validation error ("priority must be one of
    ..."). Anything not in that list is treated as a potential leak
    vector and replaced with `generic_message`.
    """
    expected = (RateLimitExceeded,) + tuple(expected)

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            try:
                return func(*args, **kwargs)
            except expected as exc:
                logger.warning("expected error in %s: %s", func.__name__, exc)
                return {"status": "error", "error": str(exc)}
            except Exception:  # noqa: BLE001 -- intentionally broad
                logger.exception("unhandled error in %s", func.__name__)
                return {"status": "error", "error": generic_message}

        return wrapper

    return decorator
