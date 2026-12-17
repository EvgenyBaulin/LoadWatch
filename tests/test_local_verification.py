"""Локальное подтверждение без DNS: только при ``ALLOW_PRIVATE_TARGETS=true``."""

import uuid
from collections.abc import Callable, Iterator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from loadwatch.config import Settings
from loadwatch.models import Site, User, VerificationStatus
from loadwatch.security.ssrf import TargetResolutionError
from loadwatch.verification import local
from loadwatch.verification.local import confirm_locally


@pytest.fixture
def session(clean_database: str) -> Iterator[Session]:
    engine = create_engine(clean_database)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


@pytest.fixture
def site(session: Session) -> Site:
    user = User(email="local@example.com", password_hash="x")
    session.add(user)
    session.flush()
    site = Site(owner_id=user.id, name="local", url="http://127.0.0.1:8081")
    session.add(site)
    session.commit()
    return site


def fake_resolver(*addresses: str) -> Callable[[str, int], list[str]]:
    def resolve(host: str, port: int) -> list[str]:
        if not addresses:
            raise TargetResolutionError(host)
        return list(addresses)

    return resolve


def set_url(session: Session, site: Site, url: str) -> None:
    site.url = url
    session.commit()


def test_public_domain_is_refused(
    session: Session, site: Site, make_settings: Callable[..., Settings]
) -> None:
    set_url(session, site, "https://example.com")
    ok, text = confirm_locally(
        session, make_settings(allow_private_targets=True), site.id, fake_resolver("93.184.216.34")
    )

    assert not ok
    assert "public address" in text
    assert "DNS TXT" in text
    session.refresh(site)
    assert site.verification_status == VerificationStatus.PENDING.value


def test_mixed_addresses_are_refused(
    session: Session, site: Site, make_settings: Callable[..., Settings]
) -> None:
    set_url(session, site, "https://mixed.test")
    ok, _ = confirm_locally(
        session,
        make_settings(allow_private_targets=True),
        site.id,
        fake_resolver("10.0.0.5", "93.184.216.34"),
    )

    assert not ok


def test_private_hostname_is_accepted(
    session: Session, site: Site, make_settings: Callable[..., Settings]
) -> None:
    set_url(session, site, "http://app.internal:8081")
    ok, _ = confirm_locally(
        session, make_settings(allow_private_targets=True), site.id, fake_resolver("10.0.0.5")
    )

    assert ok
    session.refresh(site)
    assert site.verification_status == VerificationStatus.VERIFIED.value


def test_literal_loopback_is_accepted_without_dns(
    session: Session, site: Site, make_settings: Callable[..., Settings]
) -> None:
    ok, _ = confirm_locally(
        session, make_settings(allow_private_targets=True), site.id, fake_resolver()
    )

    assert ok


def test_unresolvable_host_is_refused(
    session: Session, site: Site, make_settings: Callable[..., Settings]
) -> None:
    set_url(session, site, "https://nowhere.invalid")
    ok, text = confirm_locally(
        session, make_settings(allow_private_targets=True), site.id, fake_resolver()
    )

    assert not ok
    assert "cannot resolve" in text
    session.refresh(site)
    assert site.verification_status == VerificationStatus.PENDING.value


def test_refused_when_private_targets_are_not_allowed(
    session: Session, site: Site, make_settings: Callable[..., Settings]
) -> None:
    ok, text = confirm_locally(session, make_settings(allow_private_targets=False), site.id)

    assert not ok
    assert "ALLOW_PRIVATE_TARGETS" in text
    session.refresh(site)
    assert site.verification_status == VerificationStatus.PENDING.value
    assert site.verified_at is None


def test_unknown_site(session: Session, make_settings: Callable[..., Settings]) -> None:
    ok, text = confirm_locally(session, make_settings(allow_private_targets=True), uuid.uuid4())

    assert not ok
    assert "not found" in text


def test_marks_site_verified(
    session: Session, site: Site, make_settings: Callable[..., Settings]
) -> None:
    ok, _ = confirm_locally(session, make_settings(allow_private_targets=True), site.id)

    assert ok
    session.refresh(site)
    assert site.verification_status == VerificationStatus.VERIFIED.value
    assert site.verification_method is None
    assert site.verified_at is not None
    assert site.last_verified_at is not None


def test_repeat_keeps_first_verification_time(
    session: Session, site: Site, make_settings: Callable[..., Settings]
) -> None:
    settings = make_settings(allow_private_targets=True)
    confirm_locally(session, settings, site.id)
    session.refresh(site)
    first = site.verified_at

    confirm_locally(session, settings, site.id)
    session.refresh(site)

    assert site.verified_at == first


@pytest.mark.parametrize("argv", [[], ["not-a-uuid"], [str(uuid.uuid4()), "extra"]])
def test_main_rejects_wrong_arguments(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert local.main(argv) == 2
    assert "usage" in capsys.readouterr().out


def test_main_refuses_without_permission(
    site: Site,
    make_settings: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(local, "get_settings", lambda: make_settings(allow_private_targets=False))

    assert local.main([str(site.id)]) == 1
    assert capsys.readouterr().out.startswith("FAILED")


def test_main_confirms_site(
    session: Session,
    site: Site,
    make_settings: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(local, "get_settings", lambda: make_settings(allow_private_targets=True))

    assert local.main([str(site.id)]) == 0
    assert capsys.readouterr().out.startswith("OK")
    session.refresh(site)
    assert site.verification_status == VerificationStatus.VERIFIED.value
