"""Двухфазная DNS-проверка: рекурсивный резолвер, затем серверы зоны."""

from __future__ import annotations

import pytest

from loadwatch.security.ssrf import parse_target_url
from loadwatch.verification import VerificationOutcome
from loadwatch.verification.dns_txt import (
    AUTH_MAX_SERVERS,
    DnsTxtVerifier,
    TxtLookupError,
    _default_query,
    _txt_from_message,
    _zone_name_servers,
    authoritative_txt_lookup,
)

TARGET = parse_target_url("https://shop.example.com")
TOKEN = "a" * 32
RECORD = f"loadwatch-verify={TOKEN}"


class Recorder:
    """Фейковый поиск: считает вызовы, возвращает записи или бросает ошибку."""

    def __init__(self, result: list[str] | Exception) -> None:
        self.result = result
        self.calls = 0

    def __call__(self, host: str) -> list[str]:
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _verify(recursive: Recorder, authoritative: Recorder) -> VerificationOutcome:
    return DnsTxtVerifier(recursive, authoritative).verify(TARGET, TOKEN).outcome


def test_recursive_hit_skips_authoritative() -> None:
    auth = Recorder([])
    assert _verify(Recorder([RECORD]), auth) is VerificationOutcome.VERIFIED
    assert auth.calls == 0


@pytest.mark.parametrize("cached", [[], ["v=spf1 -all"]])
def test_authoritative_finds_token_hidden_by_cache(cached: list[str]) -> None:
    assert (
        _verify(Recorder(cached), Recorder(["v=spf1 -all", RECORD])) is VerificationOutcome.VERIFIED
    )


def test_authoritative_failure_keeps_token_not_found() -> None:
    auth = Recorder(TxtLookupError("no server"))
    assert _verify(Recorder([]), auth) is VerificationOutcome.TOKEN_NOT_FOUND


def test_authoritative_crash_keeps_token_not_found() -> None:
    assert (
        _verify(Recorder([]), Recorder(RuntimeError("boom"))) is VerificationOutcome.TOKEN_NOT_FOUND
    )


def test_recursive_error_authoritative_found() -> None:
    result = _verify(Recorder(TxtLookupError("Timeout")), Recorder([RECORD]))
    assert result is VerificationOutcome.VERIFIED


def test_both_fail_is_error() -> None:
    result = _verify(Recorder(TxtLookupError("Timeout")), Recorder(TxtLookupError("x")))
    assert result is VerificationOutcome.ERROR


def test_recursive_error_authoritative_without_token_is_error() -> None:
    assert _verify(Recorder(TxtLookupError("Timeout")), Recorder([])) is VerificationOutcome.ERROR


# --- authoritative_txt_lookup ---


class FakeZone:
    """Подмена резолва и запросов к серверам зоны."""

    def __init__(self, ns: dict[str, list[str]], answers: dict[str, list[str] | None]) -> None:
        self.ns = ns  # имя NS -> адреса (A и AAAA вместе)
        self.answers = answers
        self.queried: list[str] = []
        self.now = 0.0

    def resolve(self, name: str, rdtype: str, timeout: float) -> list[str]:
        if rdtype == "NS":
            return list(self.ns) if name == "example.com" else []
        v6 = rdtype == "AAAA"
        return [a for a in self.ns.get(name, []) if (":" in a) == v6]

    def query(self, host: str, address: str, timeout: float) -> list[str] | None:
        assert host == "shop.example.com"
        self.queried.append(address)
        return self.answers.get(address)

    def clock(self) -> float:
        return self.now

    def run(self) -> list[str]:
        return authoritative_txt_lookup(
            "shop.example.com", resolve=self.resolve, query=self.query, clock=self.clock
        )


def test_lookup_uses_zone_servers_and_stops_at_first_answer() -> None:
    zone = FakeZone(
        {"ns1.example.net.": ["8.8.8.8"], "ns2.example.net.": ["1.1.1.1"]},
        {"8.8.8.8": None, "1.1.1.1": [RECORD]},
    )
    assert zone.run() == [RECORD]
    assert zone.queried == ["8.8.8.8", "1.1.1.1"]


def test_first_non_empty_answer_stops_the_loop() -> None:
    zone = FakeZone(
        {"ns1.example.net.": ["8.8.8.8"], "ns2.example.net.": ["1.1.1.1"]},
        {"8.8.8.8": [RECORD], "1.1.1.1": ["other"]},
    )
    assert zone.run() == [RECORD]
    assert zone.queried == ["8.8.8.8"]


def test_empty_then_token_on_second_server() -> None:
    zone = FakeZone(
        {"ns1.example.net.": ["8.8.8.8"], "ns2.example.net.": ["1.1.1.1"]},
        {"8.8.8.8": [], "1.1.1.1": [RECORD]},
    )
    assert zone.run() == [RECORD]
    assert zone.queried == ["8.8.8.8", "1.1.1.1"]


def test_two_empty_answers_stop_with_empty_list() -> None:
    zone = FakeZone(
        {f"ns{i}.example.net.": [f"8.8.8.{i}"] for i in range(1, 5)},
        {f"8.8.8.{i}": [] for i in range(1, 5)},
    )
    assert zone.run() == []
    assert len(zone.queried) == 2


def test_ipv4_addresses_are_tried_before_ipv6() -> None:
    zone = FakeZone(
        {"ns1.example.net.": ["2606:4700::1111", "8.8.8.8"], "ns2.example.net.": ["1.1.1.1"]},
        {},
    )
    with pytest.raises(TxtLookupError):
        zone.run()
    assert zone.queried == ["8.8.8.8", "1.1.1.1", "2606:4700::1111"]


def test_lame_lame_good() -> None:
    zone = FakeZone(
        {f"ns{i}.example.net.": [f"8.8.8.{i}"] for i in range(1, 4)},
        {"8.8.8.1": None, "8.8.8.2": None, "8.8.8.3": [RECORD]},
    )
    assert zone.run() == [RECORD]
    assert len(zone.queried) == 3


def test_lame_server_then_good_one() -> None:
    zone = FakeZone(
        {"ns1.example.net.": ["8.8.8.8"], "ns2.example.net.": ["1.1.1.1"]},
        {"8.8.8.8": None, "1.1.1.1": [RECORD]},
    )
    assert zone.run() == [RECORD]


def test_flood_of_addresses_from_one_ns_is_capped() -> None:
    flood = [f"8.8.{i}.{j}" for i in range(1, 5) for j in range(1, 51)]
    zone = FakeZone({"ns.example.net.": flood}, {})
    with pytest.raises(TxtLookupError):
        zone.run()
    assert len(zone.queried) == AUTH_MAX_SERVERS


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.1",
        "172.16.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "224.0.0.1",
        "0.0.0.0",
        "240.0.0.1",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "2002:7f00:1::1",
        "::127.0.0.1",
        "::7f00:1",
        "fec0::1",
        "64:ff9b::7f00:1",
        "2001:0:4136:e378:8000:63bf:80ff:fffe",
    ],
)
def test_non_public_addresses_never_queried(address: str) -> None:
    zone = FakeZone({"ns.evil.test.": [address]}, {address: [RECORD]})
    with pytest.raises(TxtLookupError):
        zone.run()
    assert zone.queried == []


def test_private_ns_skipped_but_public_one_used() -> None:
    zone = FakeZone(
        {"a.evil.test.": ["127.0.0.1"], "b.example.net.": ["8.8.4.4"]},
        {"127.0.0.1": [RECORD], "8.8.4.4": []},
    )
    assert zone.run() == []
    assert zone.queried == ["8.8.4.4"]


def test_private_filter_holds_when_private_targets_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOW_PRIVATE_TARGETS", "true")
    zone = FakeZone({"ns.evil.test.": ["127.0.0.1"]}, {"127.0.0.1": [RECORD]})
    with pytest.raises(TxtLookupError):
        zone.run()
    assert zone.queried == []


def test_at_most_four_servers() -> None:
    addresses = [f"8.8.8.{i}" for i in range(1, 9)]
    zone = FakeZone({f"ns{i}.example.net.": [a] for i, a in enumerate(addresses)}, {})
    with pytest.raises(TxtLookupError):
        zone.run()
    assert zone.queried == addresses[:AUTH_MAX_SERVERS]


def test_budget_is_respected() -> None:
    zone = FakeZone({f"ns{i}.example.net.": [f"8.8.8.{i}"] for i in range(1, 5)}, {})

    def slow_query(host: str, address: str, timeout: float) -> list[str] | None:
        zone.queried.append(address)
        assert timeout <= 1.5
        zone.now += timeout  # запрос использует весь выданный таймаут
        return None

    with pytest.raises(TxtLookupError):
        authoritative_txt_lookup(
            "shop.example.com", resolve=zone.resolve, query=slow_query, clock=zone.clock
        )
    assert len(zone.queried) == 4  # 1.5 + 1.5 + 1.5 + остаток 0.5
    assert zone.now <= 5.0


def test_no_zone_is_lookup_error() -> None:
    with pytest.raises(TxtLookupError):
        authoritative_txt_lookup(
            "shop.example.com", resolve=lambda n, t, s: [], query=lambda *a: None
        )


def test_default_query_clears_recursion_and_falls_back_to_tcp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import dns.flags
    import dns.message
    import dns.query
    import dns.rrset

    from loadwatch.verification.dns_txt import _default_query

    sent: list[tuple[str, str, int]] = []

    def reply(query: dns.message.Message, truncated: bool) -> dns.message.Message:
        response = dns.message.make_response(query)
        response.flags |= dns.flags.AA
        response.answer.append(
            dns.rrset.from_text("shop.example.com.", 60, "IN", "TXT", f'"{RECORD}"')
        )
        if truncated:
            response.flags |= dns.flags.TC
        return response

    def fake_udp(q: dns.message.Message, where: str, **kw: object) -> dns.message.Message:
        assert not q.flags & dns.flags.RD
        sent.append(("udp", where, int(str(kw["port"]))))
        return reply(q, truncated=True)

    def fake_tcp(q: dns.message.Message, where: str, **kw: object) -> dns.message.Message:
        sent.append(("tcp", where, int(str(kw["port"]))))
        return reply(q, truncated=False)

    monkeypatch.setattr(dns.query, "udp", fake_udp)
    monkeypatch.setattr(dns.query, "tcp", fake_tcp)
    assert _default_query("shop.example.com", "8.8.8.8", 2.0) == [RECORD]
    assert sent == [("udp", "8.8.8.8", 53), ("tcp", "8.8.8.8", 53)]


def test_default_query_servfail_is_no_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    import dns.message
    import dns.query
    import dns.rcode

    from loadwatch.verification.dns_txt import _default_query

    def fake_udp(q: dns.message.Message, where: str, **kw: object) -> dns.message.Message:
        response = dns.message.make_response(q)
        response.set_rcode(dns.rcode.SERVFAIL)
        return response

    monkeypatch.setattr(dns.query, "udp", fake_udp)
    assert _default_query("shop.example.com", "8.8.8.8", 2.0) is None


def _message(*rrsets: str, aa: bool = True) -> object:
    import dns.flags
    import dns.message
    import dns.rrset

    response = dns.message.make_response(dns.message.make_query("shop.example.com", "TXT"))
    if aa:
        response.flags |= dns.flags.AA
    for text in rrsets:
        name, rdtype, data = text.split(" ", 2)
        response.answer.append(dns.rrset.from_text(name, 60, "IN", rdtype, data))
    return response


def test_txt_from_message_filters_owner_and_cname() -> None:
    msg = _message(
        'SHOP.Example.COM. TXT "mine"',
        'other.example.com. TXT "foreign"',
    )
    assert _txt_from_message(msg, "shop.example.com") == ["mine"]  # type: ignore[arg-type]
    cname_only = _message("shop.example.com. CNAME target.example.net.")
    assert _txt_from_message(cname_only, "shop.example.com") == []  # type: ignore[arg-type]


def test_reply_without_aa_is_not_an_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    import dns.message
    import dns.query

    def fake_udp(q: dns.message.Message, where: str, **kw: object) -> object:
        return _message('shop.example.com. TXT "x"', aa=False)

    monkeypatch.setattr(dns.query, "udp", fake_udp)
    assert _default_query("shop.example.com", "8.8.8.8", 2.0) is None


def test_default_query_bounds_udp_plus_tcp_by_one_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import dns.flags
    import dns.message
    import dns.query

    now = [0.0]
    seen: dict[str, float] = {}

    def fake_udp(q: dns.message.Message, where: str, **kw: object) -> object:
        seen["udp"] = float(str(kw["timeout"]))
        now[0] += 1.5  # UDP съел почти весь таймаут и вернул усечённый ответ
        response = _message()
        response.flags |= dns.flags.TC  # type: ignore[attr-defined]
        return response

    def fake_tcp(q: dns.message.Message, where: str, **kw: object) -> object:
        seen["tcp"] = float(str(kw["timeout"]))
        now[0] += seen["tcp"]
        return _message('shop.example.com. TXT "x"')

    monkeypatch.setattr(dns.query, "udp", fake_udp)
    monkeypatch.setattr(dns.query, "tcp", fake_tcp)
    assert _default_query("shop.example.com", "8.8.8.8", 2.0, clock=lambda: now[0]) == ["x"]
    assert seen["udp"] == 2.0
    assert seen["tcp"] == pytest.approx(0.5)
    assert now[0] <= 2.0

    # Остаток меньше минимума — TCP не начинаем.
    now[0] = 0.0
    seen.clear()

    def slow_udp(q: dns.message.Message, where: str, **kw: object) -> object:
        now[0] += 1.9
        response = _message()
        response.flags |= dns.flags.TC  # type: ignore[attr-defined]
        return response

    monkeypatch.setattr(dns.query, "udp", slow_udp)
    assert _default_query("shop.example.com", "8.8.8.8", 2.0, clock=lambda: now[0]) is None
    assert "tcp" not in seen


def test_zone_walk_goes_up_to_parent() -> None:
    asked: list[str] = []

    def resolve(name: str, rdtype: str, timeout: float) -> list[str]:
        asked.append(name)
        return ["ns.example.net."] if name == "example.com" else []

    assert _zone_name_servers("a.b.example.com", resolve, 5.0, lambda: 0.0) == ["ns.example.net."]
    assert asked == ["a.b.example.com", "b.example.com", "example.com"]


def test_zone_walk_budget_exhausted_and_single_label() -> None:
    with pytest.raises(TxtLookupError):
        _zone_name_servers("example.com", lambda n, t, s: ["ns."], 5.0, lambda: 4.9)
    asked: list[str] = []

    def resolve(name: str, rdtype: str, timeout: float) -> list[str]:
        asked.append(name)
        return []

    assert _zone_name_servers("localhost", resolve, 5.0, lambda: 0.0) == []
    assert asked == []
