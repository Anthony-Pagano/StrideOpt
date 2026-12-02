"""Polite HTTP client: the only code allowed to make network requests.

Identifies itself with a contact address, obeys robots.txt (including
Crawl-delay), spaces requests to each host by at least MIN_INTERVAL_FLOOR_S,
and backs off on 429 and 5xx. A server that asks for a wait longer than
MAX_RETRY_AFTER_S is left alone rather than waited on; a shorter wait is
never cut. Time and sleeping are injected so tests never wait and never open
a socket.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

ROBOTS_TOKEN = "StrideOpt"
MAX_REDIRECTS = 5
MIN_INTERVAL_FLOOR_S = 2.0  # no setting or flag may space requests to a host closer
MAX_RETRY_AFTER_S = 3600.0
_CHUNK_BYTES = 64 * 1024


class FetchError(Exception):
    """A fetch failed."""


class SourceBlocked(FetchError):
    """401, 403, or an HTML page where a file was expected."""


class RobotsDisallowed(FetchError):
    """robots.txt forbids the URL; it was never requested."""


class MissingContact(FetchError):
    """No contact address was supplied for the User-Agent."""


class _Host:
    """Per-host politeness state."""

    def __init__(self, interval_s: float) -> None:
        self.interval_s = interval_s
        self.last_start: float | None = None
        self.robots: RobotFileParser | None = None


class PoliteClient:
    def __init__(
        self,
        *,
        contact: str,
        min_interval_s: float = 2.0,
        max_retries: int = 5,
        backoff_base_s: float = 2.0,
        backoff_cap_s: float = 300.0,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not contact or not contact.strip():
            raise MissingContact("a contact address is required for the User-Agent")
        if not (MIN_INTERVAL_FLOOR_S <= min_interval_s and math.isfinite(min_interval_s)):
            raise ValueError(
                f"the interval between requests must be at least {MIN_INTERVAL_FLOOR_S} s "
                "and finite")
        self.user_agent = f"StrideOpt/0.1 (race-results research; contact: {contact.strip()})"
        self._min_interval_s = min_interval_s
        self._max_retries = max_retries
        self._backoff_base_s = backoff_base_s
        self._backoff_cap_s = backoff_cap_s
        self._clock = clock
        self._sleep = sleep
        self._hosts: dict[str, _Host] = {}
        self._client = httpx.Client(
            transport=transport,
            follow_redirects=False,
            timeout=60,
            headers={"User-Agent": self.user_agent},
        )

    def close(self) -> None:
        self._client.close()

    @contextmanager
    def stream(self, url: str) -> Iterator[Iterator[bytes]]:
        response = self._open(url)
        try:
            yield self._chunks(response)
        finally:
            response.close()

    # -- internals ---------------------------------------------------------

    def _chunks(self, response: httpx.Response) -> Iterator[bytes]:
        try:
            yield from response.iter_bytes(_CHUNK_BYTES)
        except httpx.HTTPError as exc:
            raise FetchError(f"transport error while reading body: {type(exc).__name__}") from exc

    def _open(self, url: str) -> httpx.Response:
        """Follow redirects by hand; return an open 200 response."""
        for _ in range(MAX_REDIRECTS + 1):
            self._ensure_robots(url)
            response = self._send(url)
            if response.status_code in (301, 302, 303, 307, 308):
                location = response.headers.get("location")
                response.close()
                if not location:
                    raise FetchError(f"redirect without Location from {urlsplit(url).netloc}")
                url = urljoin(url, location)
                continue
            if response.status_code != 200:
                response.close()
                raise FetchError(f"unexpected status {response.status_code}")
            if response.headers.get("content-type", "").lower().startswith("text/html"):
                response.close()
                raise SourceBlocked("HTML page where a file was expected")
            return response
        raise FetchError(f"more than {MAX_REDIRECTS} redirects")

    def _host(self, url: str) -> tuple[str, _Host]:
        name = urlsplit(url).netloc
        if name not in self._hosts:
            self._hosts[name] = _Host(self._min_interval_s)
        return name, self._hosts[name]

    def _ensure_robots(self, url: str) -> None:
        name, host = self._host(url)
        parts = urlsplit(url)
        if host.robots is None:
            parser = self._fetch_robots(f"{parts.scheme}://{name}/robots.txt")
            host.robots = parser
            host.interval_s = max(self._min_interval_s, float(parser.crawl_delay(ROBOTS_TOKEN) or 0))
        if not host.robots.can_fetch(ROBOTS_TOKEN, url):
            raise RobotsDisallowed(f"robots.txt on {name} disallows the requested path")

    def _fetch_robots(self, url: str) -> RobotFileParser:
        """Fetch robots.txt, following redirects; only a final 404 means allow-all."""
        for _ in range(MAX_REDIRECTS + 1):
            response = self._send(url, allow_missing=True)
            try:
                status = response.status_code
                if status in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError("robots.txt redirect without Location")
                    url = urljoin(url, location)
                    continue
                parser = RobotFileParser()
                if status == 200:
                    try:
                        response.read()
                    except httpx.HTTPError as exc:
                        raise FetchError(
                            f"could not read robots.txt from {urlsplit(url).netloc}") from exc
                    parser.parse(response.text.splitlines())
                elif status == 404:
                    parser.allow_all = True
                else:
                    raise FetchError(f"unexpected status {status} for robots.txt")
                return parser
            finally:
                response.close()
        raise FetchError(f"robots.txt redirected more than {MAX_REDIRECTS} times")

    def _pace(self, host: _Host, wait_s: float = 0.0) -> None:
        """Sleep until the host interval (or a longer back-off) has passed."""
        if host.last_start is not None:
            target = host.last_start + max(host.interval_s, wait_s)
            remaining = target - self._clock()
            if remaining > 0:
                self._sleep(remaining)
        host.last_start = self._clock()

    def _send(self, url: str, *, allow_missing: bool = False) -> httpx.Response:
        """One paced request with retry on 429 and 5xx. Returns an open response."""
        _, host = self._host(url)
        wait_s = 0.0
        for attempt in range(self._max_retries + 1):
            self._pace(host, wait_s)
            try:
                response = self._client.send(self._client.build_request("GET", url), stream=True)
            except httpx.HTTPError as exc:
                raise FetchError(f"request failed: {type(exc).__name__}") from exc
            status = response.status_code
            if status in (401, 403):
                response.close()
                raise SourceBlocked(f"HTTP {status} from {urlsplit(url).netloc}")
            if status == 429 or status >= 500:
                retry_after = self._retry_after(response)
                response.close()
                if retry_after is not None and retry_after > MAX_RETRY_AFTER_S:
                    raise FetchError(
                        f"{urlsplit(url).netloc} asked to wait {retry_after:.0f} s; giving up")
                if attempt == self._max_retries:
                    raise FetchError(f"HTTP {status} after {self._max_retries} retries")
                if retry_after is not None:
                    wait_s = retry_after
                else:
                    wait_s = min(self._backoff_cap_s, self._backoff_base_s * 2**attempt)
                continue
            if status == 404 and allow_missing:
                return response
            if 400 <= status < 500:
                response.close()
                raise FetchError(f"HTTP {status}")
            return response
        raise FetchError("retries exhausted")  # pragma: no cover

    @staticmethod
    def _retry_after(response: httpx.Response) -> float | None:
        value = response.headers.get("retry-after")
        if value is None:
            return None
        value = value.strip()
        if value.isdigit():
            return float(value)
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
