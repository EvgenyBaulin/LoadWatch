"""Профиль нагрузки после лимитов сервера: пересчёт без сохранения и без базы данных."""

from __future__ import annotations

from typing import Any

from loadwatch.config import Settings
from loadwatch.runner.profiles import ProfileLimits, profile_from_dict
from loadwatch.schemas.scenario import ClampedFieldOut, EffectiveProfileOut, EffectiveProfileRequest


class ProfileService:
    """Те же правила обрезки, что у запуска и у ``effective_load_profile`` сценария."""

    def __init__(self, settings: Settings) -> None:
        self._limits = ProfileLimits(
            max_rate=settings.max_rps, max_duration_sec=settings.max_duration_sec
        )

    def effective(self, request: EffectiveProfileRequest) -> EffectiveProfileOut:
        """Профиль после обрезки и список полей, значения которых сервер изменил."""
        requested: dict[str, Any] = request.load_profile.model_dump()
        effective = profile_from_dict(requested).clamp(self._limits).to_dict()
        clamped = [
            ClampedFieldOut(field=key, requested=float(value), effective=float(effective[key]))
            for key, value in requested.items()
            if isinstance(value, int | float)
            and not isinstance(value, bool)
            and isinstance(effective.get(key), int | float)
            and abs(float(value) - float(effective[key])) > 1e-9
        ]
        return EffectiveProfileOut(effective_load_profile=effective, clamped=clamped)
