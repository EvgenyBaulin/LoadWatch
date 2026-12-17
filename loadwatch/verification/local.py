"""``python -m loadwatch.verification.local <site_id>``: подтверждение без DNS.

Только для локальной разработки и демо: у адресов вроде ``127.0.0.1`` или имени
контейнера нет DNS-зоны, TXT-запись для них добавить нельзя. Команда работает
лишь при ``ALLOW_PRIVATE_TARGETS=true`` и только для сайта с локальным адресом
(литеральный непубличный IP или имя, все адреса которого непубличные) — на боевом
сервере настройка выключена, а публичный сайт подтверждается только TXT-записью.

Подтверждение действует, пока включён ``ALLOW_PRIVATE_TARGETS=true``: при каждой
перепроверке (``REVERIFY_DAYS``) оно продлевается без сетевых запросов. Если
настройку выключить, ближайшая перепроверка снимет подтверждение.
"""

from __future__ import annotations

import ipaddress
import sys
import uuid

from sqlalchemy.orm import Session

from loadwatch.config import Settings, get_settings
from loadwatch.db import create_db_engine, create_session_factory, utcnow
from loadwatch.models import Site, VerificationStatus
from loadwatch.security import ssrf


def _check_local_address(url: str, resolver: ssrf.Resolver) -> str | None:
    """Возвращает причину отказа, если адрес сайта не локальный; ``None`` — адрес локальный."""
    try:
        target = ssrf.parse_target_url(url, allow_private=True)
        addresses: list[str] = []

        def recording_resolver(host: str, port: int) -> list[str]:
            addresses.extend(resolver(host, port))
            return addresses

        pinned = ssrf.resolve_target(target, resolver=recording_resolver, allow_private=True)
    except ssrf.TargetResolutionError:
        return f"cannot resolve the address of site {url}"
    except ssrf.TargetForbiddenError as exc:
        return f"site {url} has a forbidden address: {exc}"
    ips = [ipaddress.ip_address(a.split("%", 1)[0]) for a in addresses] or [pinned.ip]
    if any(ip.is_global for ip in ips):
        return f"site {url} has a public address: confirm it with a DNS TXT record"
    return None


def confirm_locally(
    session: Session,
    settings: Settings,
    site_id: uuid.UUID,
    resolver: ssrf.Resolver = ssrf.system_resolver,
) -> tuple[bool, str]:
    """Помечает сайт с локальным адресом подтверждённым; возвращает (успех, сообщение)."""
    if not settings.allow_private_targets:
        return False, "allowed only with ALLOW_PRIVATE_TARGETS=true (local development)"
    site = session.get(Site, site_id)
    if site is None:
        return False, f"site {site_id} not found"
    reason = _check_local_address(site.url, resolver)
    if reason is not None:
        return False, reason
    now = utcnow()
    if not site.is_verified:
        site.verified_at = now
    site.verification_status = VerificationStatus.VERIFIED.value
    site.verification_method = None  # ни один способ проверки не выполнялся
    site.last_verified_at = now
    site.verification_checked_at = now
    session.commit()
    return True, f"site {site.url} marked as verified"


def main(argv: list[str] | None = None) -> int:
    """Точка входа: код выхода 0 — сайт помечен подтверждённым."""
    args = sys.argv[1:] if argv is None else argv
    try:
        (raw_id,) = args
        site_id = uuid.UUID(raw_id)
    except ValueError:
        print("usage: python -m loadwatch.verification.local <site_id>")  # вывод CLI
        return 2
    settings = get_settings()
    engine = create_db_engine(settings)
    try:
        with create_session_factory(engine)() as session:
            ok, text = confirm_locally(session, settings, site_id)
    finally:
        engine.dispose()
    print(("OK: " if ok else "FAILED: ") + text)  # вывод CLI
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
