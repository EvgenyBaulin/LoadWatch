"""Верификатор владения DNS TXT (сеть подменена)."""

from collections.abc import Callable

import pytest

from loadwatch.config import Settings
from loadwatch.security.ssrf import parse_target_url
from loadwatch.verification import (
    DnsTxtVerifier,
    VerificationOutcome,
    VerifierRegistry,
    default_registry,
)
from loadwatch.verification.dns_txt import TxtLookupError

TOKEN = "0123456789abcdef0123456789abcdef"
TARGET = parse_target_url("https://example.com")


def test_dns_instructions() -> None:
    info = DnsTxtVerifier(lambda host: []).instructions(TARGET, TOKEN)
    assert (info.method, info.record_name, info.record_value) == (
        "dns",
        "example.com",
        f"loadwatch-verify={TOKEN}",
    )


def test_dns_verified_among_other_records() -> None:
    records = ["v=spf1 -all", f"  loadwatch-verify={TOKEN} ", "google-site-verification=x"]
    looked_up: list[str] = []

    def lookup(host: str) -> list[str]:
        looked_up.append(host)
        return records

    assert DnsTxtVerifier(lookup).verify(TARGET, TOKEN).ok
    assert looked_up == ["example.com"]


@pytest.mark.parametrize(
    "records",
    [[], ["loadwatch-verify=wrong"], [f"loadwatch-verify={TOKEN}extra"], [TOKEN]],
)
def test_dns_token_not_found(records: list[str]) -> None:
    result = DnsTxtVerifier(lambda host: records).verify(TARGET, TOKEN)
    assert result.outcome is VerificationOutcome.TOKEN_NOT_FOUND


def test_dns_lookup_error_is_not_loss_of_ownership() -> None:
    def failing(host: str) -> list[str]:
        raise TxtLookupError("Timeout")

    result = DnsTxtVerifier(failing).verify(TARGET, TOKEN)
    assert result.outcome is VerificationOutcome.ERROR


def test_dns_needs_domain_name() -> None:
    target = parse_target_url("http://93.184.216.34")
    assert (
        DnsTxtVerifier(lambda host: []).verify(target, TOKEN).outcome is VerificationOutcome.ERROR
    )


def test_registry_polymorphism(make_settings: Callable[..., Settings]) -> None:
    registry = default_registry(make_settings())
    assert isinstance(registry.get("dns"), DnsTxtVerifier)
    assert [v.method for v in registry.all()] == ["dns"]
    for removed in ("http", "email"):
        with pytest.raises(KeyError):
            registry.get(removed)


def test_registry_is_injectable() -> None:
    verifier = DnsTxtVerifier(lambda host: [])
    assert VerifierRegistry([verifier]).get("dns") is verifier


class FakeAnswerRecord:
    def __init__(self, *parts: bytes) -> None:
        self.strings = parts


def _no_system_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolver без чтения ``/etc/resolv.conf``: тесты не зависят от настроек машины."""
    import dns.resolver

    def init(self: dns.resolver.Resolver, *args: object, **kwargs: object) -> None:
        self.lifetime = 5.0

    monkeypatch.setattr(dns.resolver.Resolver, "__init__", init)


def test_dnspython_lookup_without_resolver_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    import dns.resolver

    from loadwatch.verification.dns_txt import dnspython_txt_lookup

    def init(self: object, *args: object, **kwargs: object) -> None:
        raise dns.resolver.NoResolverConfiguration()  # type: ignore[no-untyped-call]

    monkeypatch.setattr(dns.resolver.Resolver, "__init__", init)
    with pytest.raises(TxtLookupError):
        dnspython_txt_lookup("example.com")


def test_dnspython_lookup_joins_split_records(monkeypatch: pytest.MonkeyPatch) -> None:
    import dns.resolver

    from loadwatch.verification.dns_txt import dnspython_txt_lookup

    def fake_resolve(self: object, host: str, rdtype: str) -> list[FakeAnswerRecord]:
        assert (host, rdtype) == ("example.com", "TXT")
        return [FakeAnswerRecord(b"loadwatch-verify=", b"abc")]

    _no_system_config(monkeypatch)
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", fake_resolve)
    assert dnspython_txt_lookup("example.com") == ["loadwatch-verify=abc"]


@pytest.mark.parametrize(
    ("error", "expected"),
    [("NXDOMAIN", []), ("NoAnswer", []), ("LifetimeTimeout", TxtLookupError)],
)
def test_dnspython_lookup_errors(
    monkeypatch: pytest.MonkeyPatch, error: str, expected: object
) -> None:
    import dns.resolver

    from loadwatch.verification.dns_txt import dnspython_txt_lookup

    def fake_resolve(self: object, host: str, rdtype: str) -> None:
        raise getattr(dns.resolver, error)()

    _no_system_config(monkeypatch)
    monkeypatch.setattr(dns.resolver.Resolver, "resolve", fake_resolve)
    if expected == []:
        assert dnspython_txt_lookup("example.com") == []
    else:
        with pytest.raises(TxtLookupError):
            dnspython_txt_lookup("example.com")
