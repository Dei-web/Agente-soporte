"""HTTP client factory with retry, timeout and basic-auth support."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, ParamSpec, TypeVar, cast

import httpx
from tenacity import (
    RetryCallState,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app_logging import get_logger

if TYPE_CHECKING:
    from collections.abc import Callable

_P = ParamSpec("_P")
_R = TypeVar("_R")

logger = get_logger(__name__)


@dataclass(frozen=True)
class HttpClientConfig:
    base_url: str
    timeout_seconds: float = 30.0
    max_retries: int = 3
    requests_per_minute: int = 60
    user_agent: str = "agente-documentador/0.1"


class _TokenBucket:
    def __init__(self, rate_per_minute: int) -> None:
        self._capacity = float(rate_per_minute)
        self._tokens = float(rate_per_minute)
        self._rate_per_sec = rate_per_minute / 60.0
        self._last_refill = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                elapsed = now - self._last_refill
                self._tokens = min(self._capacity, self._tokens + elapsed * self._rate_per_sec)
                self._last_refill = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                deficit = 1.0 - self._tokens
                wait_for = deficit / self._rate_per_sec
            time.sleep(wait_for)


class _RateLimitedTransport(httpx.BaseTransport):
    def __init__(self, inner: httpx.BaseTransport, bucket: _TokenBucket) -> None:
        self._inner = inner
        self._bucket = bucket

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self._bucket.acquire()
        return self._inner.handle_request(request)


def make_http_client(
    config: HttpClientConfig,
    *,
    auth: httpx.Auth | tuple[str, str] | None = None,
) -> httpx.Client:
    base_transport = httpx.HTTPTransport(retries=config.max_retries)
    bucket = _TokenBucket(rate_per_minute=config.requests_per_minute)
    transport = _RateLimitedTransport(base_transport, bucket)

    return httpx.Client(
        base_url=config.base_url,
        timeout=httpx.Timeout(config.timeout_seconds),
        transport=transport,
        auth=auth,
        headers={"User-Agent": config.user_agent, "Accept": "application/json"},
        follow_redirects=False,
    )


def _log_retry(state: RetryCallState) -> None:
    if state.outcome and state.outcome.failed:
        logger.warning(
            "http_retry",
            attempt=state.attempt_number,
            exception=str(state.outcome.exception()),
        )


def retry_idempotent_http(
    max_attempts: int = 3,
) -> Callable[[Callable[_P, _R]], Callable[_P, _R]]:
    decorator = retry(
        retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=0.5, min=1, max=10),
        before_sleep=_log_retry,
        reraise=True,
    )
    return cast("Callable[[Callable[_P, _R]], Callable[_P, _R]]", decorator)
