"""Проверка владения через TXT-запись ``loadwatch-verify=<token>``."""

from __future__ import annotations

import ipaddress
import logging
import time
from collections.abc import Callable, Iterable, Iterator
from typing import Any

import dns.exception
import dns.flags
import dns.message
import dns.name
import dns.query
import dns.rcode
import dns.rdatatype
import dns.resolver

from loadwatch.security.ssrf import TargetUrl, is_ip_allowed
from loadwatch.verification.base import (
    OwnershipVerifier,
    VerificationInstructions,
    VerificationOutcome,
    VerificationResult,
)

TXT_PREFIX = "loadwatch-verify="

logger = logging.getLogger(__name__)

TxtLookup = Callable[[str], Iterable[str]]

# Прямые запросы к серверам зоны: общий бюджет, таймаут одного запроса, число серверов.
AUTH_TOTAL_BUDGET_SEC = 5.0
AUTH_QUERY_TIMEOUT_SEC = 1.5
AUTH_MAX_SERVERS = 4
AUTH_MIN_QUERY_SEC = 0.2  # с меньшим остатком времени новый запрос не начинаем
AUTH_MAX_NS_NAMES = 8
DNS_PORT = 53

# (имя, тип записи, таймаут) -> значения записей; пустой список — записей нет.
RecordResolver = Callable[[str, str, float], list[str]]
# (имя, адрес сервера, таймаут) -> TXT-записи или None, если сервер не дал ответа NOERROR/NXDOMAIN.
ServerQuery = Callable[[str, str, float], list[str] | None]


class TxtLookupError(Exception):
    """DNS не ответил (таймаут, SERVFAIL) — результат неизвестен."""


def dnspython_txt_lookup(host: str) -> list[str]:
    """Читает TXT-записи хоста через dnspython; отсутствие записей — пустой список."""
    try:
        resolver = dns.resolver.Resolver()
        resolver.lifetime = 5.0
        answer = resolver.resolve(host, "TXT")
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException as exc:
        raise TxtLookupError(type(exc).__name__) from exc
    # Длинная TXT-запись может быть разбита на несколько строк — склеиваем.
    return [b"".join(record.strings).decode("utf-8", "replace") for record in answer]


def _default_resolve(name: str, rdtype: str, timeout: float) -> list[str]:
    """Рекурсивный резолв A/AAAA/NS; отсутствие записей — пустой список."""
    resolver = dns.resolver.Resolver()
    resolver.lifetime = timeout
    try:
        answer = resolver.resolve(name, rdtype)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException as exc:
        raise TxtLookupError(type(exc).__name__) from exc
    values: list[str] = []
    for record in answer:
        record_any: Any = record
        values.append(record_any.target.to_text() if rdtype == "NS" else str(record_any.address))
    return values


def _txt_from_message(response: dns.message.Message, host: str) -> list[str]:
    """TXT-записи хоста из ответа сервера зоны.

    CNAME здесь намеренно не разворачиваем (это касается только фазы прямых запросов;
    рекурсивный резолвер CNAME следует сам): ответ из одного CNAME даёт пустой список.
    Имя владельца сравнивается без учёта регистра, чужие имена игнорируются.
    """
    owner = dns.name.from_text(host)
    records: list[str] = []
    for rrset in response.answer:
        if rrset.rdtype == dns.rdatatype.TXT and rrset.name == owner:
            for item in rrset:
                strings: Any = getattr(item, "strings", ())
                records.append(b"".join(strings).decode("utf-8", "replace"))
    return records


def _default_query(
    host: str,
    address: str,
    timeout: float,
    *,
    clock: Callable[[], float] = time.monotonic,
) -> list[str] | None:
    """Нерекурсивный TXT-запрос к серверу зоны (порт 53); UDP, при усечении — TCP.

    ``timeout`` — предел на весь запрос: TCP получает только остаток после UDP.
    Ответом считается лишь авторитативный (флаг AA) с кодом NOERROR или NXDOMAIN;
    всё остальное — ``None``.
    """
    expiry = clock() + timeout
    query = dns.message.make_query(host, "TXT")
    query.flags &= ~dns.flags.RD
    try:
        response = dns.query.udp(query, address, timeout=timeout, port=DNS_PORT)
        if response.flags & dns.flags.TC:
            remaining = expiry - clock()
            if remaining < AUTH_MIN_QUERY_SEC:
                return None
            response = dns.query.tcp(query, address, timeout=remaining, port=DNS_PORT)
    except (dns.exception.DNSException, OSError):
        return None
    if response.rcode() not in (dns.rcode.NOERROR, dns.rcode.NXDOMAIN):
        return None
    if not response.flags & dns.flags.AA:
        return None  # lame-сервер или рекурсор с referral: данным не доверяем
    return _txt_from_message(response, host)


def _zone_name_servers(
    host: str, resolve: RecordResolver, deadline: float, clock: Callable[[], float]
) -> list[str]:
    """NS-имена ближайшей зоны: поднимаемся от хоста вверх до первого имени с NS."""
    labels = host.rstrip(".").split(".")
    for start in range(len(labels) - 1):  # одиночную метку (TLD) не спрашиваем
        remaining = deadline - clock()
        if remaining < AUTH_MIN_QUERY_SEC:
            raise TxtLookupError("authoritative budget exhausted")
        names = resolve(".".join(labels[start:]), "NS", min(AUTH_QUERY_TIMEOUT_SEC, remaining))
        if names:
            return names
    return []


def _public_server_addresses(
    ns_names: list[str], resolve: RecordResolver, deadline: float, clock: Callable[[], float]
) -> Iterator[str]:
    """Публичные адреса серверов зоны. Имена и адреса задаёт владелец зоны — то есть злоумышленник.

    Непубличные адреса (частные, loopback, link-local, CGNAT, multicast, IPv4-mapped и др.)
    отбрасываются всегда, даже при ``ALLOW_PRIVATE_TARGETS=true``.
    """
    # Сначала IPv4 (у сервера может не быть маршрута IPv6), затем IPv6.
    for rdtype in ("A", "AAAA"):
        for name in ns_names[:AUTH_MAX_NS_NAMES]:
            remaining = deadline - clock()
            if remaining < AUTH_MIN_QUERY_SEC:
                return
            try:
                found = resolve(name, rdtype, min(AUTH_QUERY_TIMEOUT_SEC, remaining))
            except TxtLookupError:
                continue
            for raw in found:
                try:
                    ip = ipaddress.ip_address(raw)
                except ValueError:
                    continue
                if is_ip_allowed(ip, allow_private=False):
                    yield str(ip)


def authoritative_txt_lookup(
    host: str,
    *,
    resolve: RecordResolver = _default_resolve,
    query: ServerQuery = _default_query,
    clock: Callable[[], float] = time.monotonic,
) -> list[str]:
    """TXT-записи хоста, полученные напрямую от авторитетных серверов его зоны.

    Обходит кэш рекурсивного резолвера (в том числе отрицательный). Адреса: сначала IPv4,
    затем IPv6, не больше ``AUTH_MAX_SERVERS``. Первый ответ с записями возвращается сразу;
    после первого пустого авторитативного ответа спрашивается ещё один сервер.
    Общий бюджет ``AUTH_TOTAL_BUDGET_SEC``. Ошибка любого рода —
    :class:`TxtLookupError`; пустой список — сервер ответил, что записей нет.
    """
    deadline = clock() + AUTH_TOTAL_BUDGET_SEC
    ns_names = _zone_name_servers(host, resolve, deadline, clock)
    if not ns_names:
        raise TxtLookupError("zone not found")
    empty_answers = 0
    for tried, address in enumerate(_public_server_addresses(ns_names, resolve, deadline, clock)):
        remaining = deadline - clock()
        if tried >= AUTH_MAX_SERVERS or remaining < AUTH_MIN_QUERY_SEC:
            break
        records = query(host, address, min(AUTH_QUERY_TIMEOUT_SEC, remaining))
        if records:
            return records
        if records is not None:
            # Пустой ответ: спрашиваем ещё один сервер (вдруг вторичный отстаёт), не больше.
            empty_answers += 1
            if empty_answers >= 2:
                break
    if empty_answers == 0:
        raise TxtLookupError("no authoritative server answered")
    return []


class DnsTxtVerifier(OwnershipVerifier):
    """Ищет TXT-запись с токеном на домене сайта."""

    method = "dns"

    def __init__(
        self,
        txt_lookup: TxtLookup = dnspython_txt_lookup,
        authoritative_lookup: TxtLookup | None = None,
    ) -> None:
        """``authoritative_lookup`` спрашивается, только если рекурсивный ответ без токена."""
        self._lookup = txt_lookup
        self._authoritative = authoritative_lookup

    def instructions(self, target: TargetUrl, token: str) -> VerificationInstructions:
        """TXT-запись на том же имени, что и сайт."""
        return VerificationInstructions(self.method, target.host, f"{TXT_PREFIX}{token}")

    def verify(self, target: TargetUrl, token: str) -> VerificationResult:
        """Ищет запись среди TXT-записей хоста."""
        if _is_ip(target.host):
            return VerificationResult(
                VerificationOutcome.ERROR, "DNS verification needs a domain name"
            )
        expected = f"{TXT_PREFIX}{token}"
        recursive_error: TxtLookupError | None = None
        try:
            records = list(self._lookup(target.host))
        except TxtLookupError as exc:
            recursive_error = exc
            records = []
        if _has_token(records, expected):
            return VerificationResult(VerificationOutcome.VERIFIED)
        # Рекурсивный резолвер мог закэшировать «записи нет» или старый набор TXT —
        # спрашиваем серверы зоны напрямую.
        if self._authoritative is not None:
            try:
                auth_records = list(self._authoritative(target.host))
            except Exception as exc:  # провал этой фазы не должен ломать результат
                logger.info("Authoritative TXT lookup failed: %s", type(exc).__name__)
                auth_records = []
            if _has_token(auth_records, expected):
                return VerificationResult(VerificationOutcome.VERIFIED)
        if recursive_error is not None:
            # Сбой рекурсивного резолвера, а у серверов зоны токена нет или они не ответили:
            # результат неизвестен.
            return VerificationResult(
                VerificationOutcome.ERROR, f"DNS lookup failed: {recursive_error}"
            )
        return VerificationResult(VerificationOutcome.TOKEN_NOT_FOUND, "TXT record not found")


def _has_token(records: Iterable[str], expected: str) -> bool:
    return any(record.strip() == expected for record in records)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True
