"""Готовые сценарии для любого сайта: заготовки, подогнанные под лимиты сервера."""

from __future__ import annotations

from typing import Any, Final

from loadwatch.config import Settings
from loadwatch.runner.profiles import ProfileLimits, profile_from_dict
from loadwatch.schemas.scenario import ScenarioIn, ScenarioTemplateOut

# Нижняя граница длительности ступени в схеме сценария.
_MIN_STEP_DURATION_SEC: Final = 5

_SLO: Final[dict[str, Any]] = {"slo_p95_ms": 1000, "slo_max_error_rate": 0.01}

_HOME: Final[dict[str, Any]] = {
    "name": "home",
    "method": "GET",
    "path": "/",
    "expected_status": ["200"],
}


def _definitions() -> list[tuple[str, bool, dict[str, Any], list[dict[str, Any]], dict[str, Any]]]:
    """Заготовки: ``(id, нужна правка, профиль, шаги, SLO)``, пока без учёта лимитов."""
    login_flow = [
        dict(_HOME),
        {
            "name": "login",
            "method": "POST",
            "path": "/login",
            "body": {
                "type": "json",
                "content": {"username": "your-username", "password": "{{secret.PASSWORD}}"},
            },
            "expected_status": ["200"],
            "extract": [{"var": "token", "source": "json", "expr": "token"}],
        },
        {
            "name": "account",
            "method": "GET",
            "path": "/account",
            "headers": {"Authorization": "Bearer {{token}}"},
            "expected_status": ["200"],
        },
    ]
    api_flow = [
        {"name": "health", "method": "GET", "path": "/api/health", "expected_status": ["200"]}
    ]
    return [
        ("quick_check", False, {"type": "constant", "rate": 2, "duration_sec": 30}, [_HOME], _SLO),
        ("normal_day", False, {"type": "constant", "rate": 10, "duration_sec": 60}, [_HOME], _SLO),
        (
            "gradual_growth",
            False,
            {"type": "ramp_up", "start_rate": 1, "end_rate": 30, "ramp_sec": 60, "hold_sec": 30},
            [_HOME],
            _SLO,
        ),
        (
            "find_ceiling",
            False,
            {
                "type": "step",
                "start_rate": 10,
                "step_rate": 10,
                "step_duration_sec": 20,
                "max_steps": 5,
                "max_error_rate": 0.05,
            },
            [_HOME],
            _SLO,
        ),
        (
            "login_flow",
            True,
            {"type": "constant", "rate": 2, "duration_sec": 30},
            login_flow,
            _SLO,
        ),
        ("api_health", True, {"type": "constant", "rate": 5, "duration_sec": 30}, api_flow, _SLO),
    ]


class ScenarioTemplateService:
    """Шаблоны сценариев, обрезанные жёсткими лимитами из настроек."""

    def __init__(self, settings: Settings) -> None:
        self._limits = ProfileLimits(
            max_rate=settings.max_rps, max_duration_sec=settings.max_duration_sec
        )

    def list_templates(self) -> list[ScenarioTemplateOut]:
        """Все шаблоны; каждый проходит ту же проверку, что и создание сценария."""
        return [
            ScenarioTemplateOut(
                id=template_id,
                needs_editing=needs_editing,
                scenario=ScenarioIn.model_validate(
                    {
                        # Человекочитаемое имя подставляет фронтенд по id.
                        "name": template_id,
                        "load_profile": self._fit(profile),
                        "flow": flow,
                        **slo,
                    }
                ),
            )
            for template_id, needs_editing, profile, flow, slo in _definitions()
        ]

    def _fit(self, profile: dict[str, Any]) -> dict[str, Any]:
        """Профиль после обрезки лимитами сервера — по той же логике, что и в запуске."""
        fitted = profile_from_dict(profile).clamp(self._limits).to_dict()
        if fitted["type"] == "step":
            # Нижняя граница схемы: при запуске раннер обрежет профиль по лимитам ещё раз.
            fitted["step_duration_sec"] = max(_MIN_STEP_DURATION_SEC, fitted["step_duration_sec"])
        return fitted
