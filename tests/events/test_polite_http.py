"""PoliteClient tests: no sockets; httpx.MockTransport plus a fake clock."""

from __future__ import annotations

import httpx
import pytest

from optimiser.events.scrapers.http import (
    MAX_RETRY_AFTER_S,
    MIN_INTERVAL_FLOOR_S,
    FetchError,
    MissingContact,
    PoliteClient,
    RobotsDisallowed,
    SourceBlocked,
)

UA = "StrideOpt/0.1 (race-results research; contact: ops@example.org)"
A = "https://a.example"
B = "https://b.example"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, d: float) -> None:
        self.sleeps.append(d)
        self.now += d


class Rig:
    def __init__(self, routes: dict, max_retries: int = 5) -> None:
        self.routes = {k: (list(v) if isinstance(v, list) else v) for k, v in routes.items()}
        self.requested: list[str] = []
        self.times: dict[str, list[float]] = {}
        self.agents: list[str] = []
        self.clock = FakeClock()
        self.client = PoliteClient(
            contact="ops@example.org",
            max_retries=max_retries,
            transport=httpx.MockTransport(self._handle),
            clock=self.clock,
            sleep=self.clock.sleep,
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requested.append(url)
        self.times.setdefault(url, []).append(self.clock.now)
        self.agents.append(request.headers["user-agent"])
        r = self.routes.get(url, httpx.Response(404))
        if isinstance(r, list):
            r = r.pop(0)
        return r

    def fetch(self, url: str) -> bytes:
        with self.client.stream(url) as chunks:
            return b"".join(chunks)


def ok(body: bytes = b"data", ctype: str = "text/csv") -> httpx.Response:
    return httpx.Response(200, content=body, headers={"content-type": ctype})


def test_user_agent_names_the_project_and_contact():
    rig = Rig({f"{A}/robots.txt": httpx.Response(404), f"{A}/f": ok()})
    rig.fetch(f"{A}/f")
    assert rig.client.user_agent == UA
    assert rig.agents == [UA, UA]


def test_blank_contact_is_refused():
    requested = []
    transport = httpx.MockTransport(lambda r: requested.append(r) or httpx.Response(200))
    for bad in ("", "   "):
        with pytest.raises(MissingContact):
            PoliteClient(contact=bad, transport=transport)
    assert requested == []


def test_robots_is_read_once_per_host_before_the_first_request():
    rig = Rig({f"{A}/robots.txt": httpx.Response(404), f"{A}/f1": ok(), f"{A}/f2": ok()})
    rig.fetch(f"{A}/f1")
    rig.fetch(f"{A}/f2")
    assert rig.requested == [f"{A}/robots.txt", f"{A}/f1", f"{A}/f2"]


def test_disallowed_path_is_refused_without_requesting_it():
    rig = Rig(
        {
            f"{A}/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /private"),
            f"{A}/private/x": ok(),
        }
    )
    with pytest.raises(RobotsDisallowed):
        rig.fetch(f"{A}/private/x")
    assert f"{A}/private/x" not in rig.requested


def test_missing_robots_allows_everything():
    rig = Rig({f"{A}/robots.txt": httpx.Response(404), f"{A}/f": ok(b"hello")})
    assert rig.fetch(f"{A}/f") == b"hello"


def test_forbidden_robots_blocks_the_source():
    rig = Rig({f"{A}/robots.txt": httpx.Response(403), f"{A}/f": ok()})
    with pytest.raises(SourceBlocked):
        rig.fetch(f"{A}/f")
    assert f"{A}/f" not in rig.requested


def test_two_requests_to_a_host_are_at_least_two_seconds_apart():
    rig = Rig({f"{A}/robots.txt": httpx.Response(404), f"{A}/f1": ok(), f"{A}/f2": ok()})
    rig.fetch(f"{A}/f1")
    rig.fetch(f"{A}/f2")
    assert rig.times[f"{A}/f2"][0] - rig.times[f"{A}/f1"][0] >= 2.0
    assert rig.times[f"{A}/f1"][0] - rig.times[f"{A}/robots.txt"][0] >= 2.0


def test_crawl_delay_raises_the_interval():
    rig = Rig(
        {
            f"{A}/robots.txt": httpx.Response(200, text="User-agent: *\nCrawl-delay: 10"),
            f"{A}/f1": ok(),
            f"{A}/f2": ok(),
        }
    )
    rig.fetch(f"{A}/f1")
    rig.fetch(f"{A}/f2")
    assert rig.times[f"{A}/f2"][0] - rig.times[f"{A}/f1"][0] >= 10.0


def test_hosts_do_not_delay_each_other():
    rig = Rig(
        {
            f"{A}/robots.txt": httpx.Response(404),
            f"{B}/robots.txt": httpx.Response(404),
            f"{A}/f": ok(),
            f"{B}/f": ok(),
        }
    )
    rig.fetch(f"{A}/f")
    rig.clock.sleeps.clear()
    rig.fetch(f"{B}/f")
    # only b's own robots -> file gap is waited; nothing is waited on a's account
    assert rig.clock.sleeps == [2.0]
    assert rig.times[f"{B}/robots.txt"][0] - rig.times[f"{A}/f"][0] < 2.0


def test_retry_after_is_honoured():
    rig = Rig(
        {
            f"{A}/robots.txt": httpx.Response(404),
            f"{A}/f": [httpx.Response(429, headers={"Retry-After": "7"}), ok(b"done")],
        }
    )
    assert rig.fetch(f"{A}/f") == b"done"
    t = rig.times[f"{A}/f"]
    assert t[1] - t[0] >= 7.0
    assert len([s for s in rig.clock.sleeps if s >= 7.0]) == 1


def test_backoff_doubles_without_retry_after():
    rig = Rig(
        {
            f"{A}/robots.txt": httpx.Response(404),
            f"{A}/f": [httpx.Response(503), httpx.Response(503), ok()],
        }
    )
    rig.fetch(f"{A}/f")
    t = rig.times[f"{A}/f"]
    assert 2.0 <= t[1] - t[0] < 3.0
    assert 4.0 <= t[2] - t[1] < 5.0


def test_gives_up_after_max_retries():
    rig = Rig(
        {f"{A}/robots.txt": httpx.Response(404), f"{A}/f": [httpx.Response(503)] * 6},
        max_retries=5,
    )
    with pytest.raises(FetchError):
        rig.fetch(f"{A}/f")
    assert rig.requested.count(f"{A}/f") == 6


def test_forbidden_file_is_not_retried():
    rig = Rig({f"{A}/robots.txt": httpx.Response(404), f"{A}/f": httpx.Response(403)})
    with pytest.raises(SourceBlocked):
        rig.fetch(f"{A}/f")
    assert rig.requested.count(f"{A}/f") == 1


def test_other_4xx_is_a_fetch_error():
    rig = Rig({f"{A}/robots.txt": httpx.Response(404), f"{A}/f": httpx.Response(410)})
    with pytest.raises(FetchError) as ei:
        rig.fetch(f"{A}/f")
    assert not isinstance(ei.value, SourceBlocked)


def test_html_where_a_file_was_expected_blocks_the_source():
    rig = Rig(
        {
            f"{A}/robots.txt": httpx.Response(404),
            f"{A}/f": ok(b"<html></html>", "text/html; charset=utf-8"),
        }
    )
    with pytest.raises(SourceBlocked):
        rig.fetch(f"{A}/f")


def test_redirect_to_another_host_checks_that_hosts_robots():
    rig = Rig(
        {
            f"{A}/robots.txt": httpx.Response(404),
            f"{B}/robots.txt": httpx.Response(404),
            f"{A}/f": httpx.Response(302, headers={"Location": f"{B}/g"}),
            f"{B}/g": ok(b"moved"),
        }
    )
    assert rig.fetch(f"{A}/f") == b"moved"
    assert rig.requested == [f"{A}/robots.txt", f"{A}/f", f"{B}/robots.txt", f"{B}/g"]


def test_redirect_loop_is_a_fetch_error():
    rig = Rig(
        {
            f"{A}/robots.txt": httpx.Response(404),
            f"{A}/f": [httpx.Response(302, headers={"Location": f"{A}/f"})] * 10,
        }
    )
    with pytest.raises(FetchError):
        rig.fetch(f"{A}/f")
    assert rig.requested.count(f"{A}/f") <= 6


def test_stream_yields_the_whole_body():
    body = bytes(range(256)) * 800  # about 200 KB
    rig = Rig({f"{A}/robots.txt": httpx.Response(404), f"{A}/f": ok(body)})
    assert rig.fetch(f"{A}/f") == body


def test_transport_error_mid_body_is_a_fetch_error():
    def broken():
        yield b"abc"
        raise httpx.ReadError("boom")

    resp = httpx.Response(200, content=broken(), headers={"content-type": "text/csv"})
    rig = Rig({f"{A}/robots.txt": httpx.Response(404), f"{A}/f": resp})
    with pytest.raises(FetchError):
        rig.fetch(f"{A}/f")


def test_robots_redirect_is_followed_and_its_rules_apply():
    rig = Rig(
        {
            f"{A}/robots.txt": httpx.Response(301, headers={"Location": f"{B}/robots.txt"}),
            f"{B}/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /private"),
            f"{A}/private/x": ok(),
        }
    )
    with pytest.raises(RobotsDisallowed):
        rig.fetch(f"{A}/private/x")
    assert f"{A}/private/x" not in rig.requested
    assert rig.requested == [f"{A}/robots.txt", f"{B}/robots.txt"]


def test_robots_redirect_loop_is_a_fetch_error():
    rig = Rig(
        {
            f"{A}/robots.txt": [httpx.Response(302, headers={"Location": f"{A}/robots.txt"})] * 10,
            f"{A}/f": ok(),
        }
    )
    with pytest.raises(FetchError):
        rig.fetch(f"{A}/f")
    assert f"{A}/f" not in rig.requested


def test_robots_with_unexpected_status_is_a_fetch_error_not_allow_all():
    rig = Rig({f"{A}/robots.txt": httpx.Response(204), f"{A}/f": ok()})
    with pytest.raises(FetchError):
        rig.fetch(f"{A}/f")
    assert f"{A}/f" not in rig.requested


@pytest.mark.parametrize("interval", [1.99, 0.1, 0.0, -2.0, float("nan"), float("inf")])
def test_an_interval_below_the_floor_is_refused(interval):
    requested = []
    transport = httpx.MockTransport(lambda r: requested.append(r) or httpx.Response(200))
    with pytest.raises(ValueError, match="at least 2"):
        PoliteClient(contact="ops@example.org", min_interval_s=interval, transport=transport)
    assert requested == []
    assert MIN_INTERVAL_FLOOR_S == 2.0


def test_an_interval_at_or_above_the_floor_is_used():
    clock = FakeClock()
    routes = {f"{A}/robots.txt": httpx.Response(404), f"{A}/f1": ok(), f"{A}/f2": ok()}
    client = PoliteClient(contact="ops@example.org", min_interval_s=3.5,
                          transport=httpx.MockTransport(lambda r: routes[str(r.url)]),
                          clock=clock, sleep=clock.sleep)
    for url in (f"{A}/f1", f"{A}/f2"):
        with client.stream(url) as chunks:
            b"".join(chunks)
    assert clock.sleeps == [3.5, 3.5]


def test_a_robots_body_that_fails_to_arrive_is_a_fetch_error():
    def broken():
        yield b"User-agent: *\n"
        raise httpx.ReadError("boom")

    robots = httpx.Response(200, content=broken(), headers={"content-type": "text/plain"})
    rig = Rig({f"{A}/robots.txt": robots, f"{A}/f": ok()})
    with pytest.raises(FetchError) as exc:
        rig.fetch(f"{A}/f")
    assert str(exc.value) == "could not read robots.txt from a.example"
    assert f"{A}/f" not in rig.requested


@pytest.mark.parametrize("header", ["3601", "86400", "Fri, 01 Jan 2100 00:00:00 GMT"])
def test_a_retry_after_beyond_the_limit_gives_up_without_waiting(header):
    rig = Rig({f"{A}/robots.txt": httpx.Response(404),
               f"{A}/f": [httpx.Response(429, headers={"Retry-After": header}), ok()]})
    with pytest.raises(FetchError) as exc:
        rig.fetch(f"{A}/f")
    assert str(exc.value).startswith("a.example asked to wait ")
    assert str(exc.value).endswith(" s; giving up")
    assert rig.requested.count(f"{A}/f") == 1
    assert all(s < MAX_RETRY_AFTER_S for s in rig.clock.sleeps)


def test_a_retry_after_message_gives_the_wait_in_whole_seconds():
    rig = Rig({f"{A}/robots.txt": httpx.Response(404),
               f"{A}/f": [httpx.Response(503, headers={"Retry-After": "7200"}), ok()]})
    with pytest.raises(FetchError, match=r"^a\.example asked to wait 7200 s; giving up$"):
        rig.fetch(f"{A}/f")


def test_a_retry_after_at_the_limit_is_waited_in_full():
    rig = Rig({f"{A}/robots.txt": httpx.Response(404),
               f"{A}/f": [httpx.Response(429, headers={"Retry-After": "3600"}), ok(b"done")]})
    assert rig.fetch(f"{A}/f") == b"done"
    t = rig.times[f"{A}/f"]
    assert t[1] - t[0] >= 3600.0 and MAX_RETRY_AFTER_S == 3600.0
