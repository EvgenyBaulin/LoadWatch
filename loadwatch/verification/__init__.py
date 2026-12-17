"""Проверка владения сайтом: TXT-запись в DNS."""

from loadwatch.config import Settings
from loadwatch.verification.base import (
    OwnershipVerifier,
    VerificationInstructions,
    VerificationOutcome,
    VerificationResult,
    VerifierRegistry,
)
from loadwatch.verification.dns_txt import DnsTxtVerifier, authoritative_txt_lookup


def default_registry(settings: Settings) -> VerifierRegistry:
    """Боевой набор верификаторов; настройки — для способов, которым они понадобятся."""
    del settings  # единственный способ (DNS TXT) настроек не требует
    return VerifierRegistry([DnsTxtVerifier(authoritative_lookup=authoritative_txt_lookup)])


__all__ = [
    "DnsTxtVerifier",
    "OwnershipVerifier",
    "VerificationInstructions",
    "VerificationOutcome",
    "VerificationResult",
    "VerifierRegistry",
    "default_registry",
]
