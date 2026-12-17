"""Готовые сценарии: доступ, состав и пригодность под любыми лимитами."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from loadwatch.config import ResourceProfile, Settings
from loadwatch.schemas.scenario import ScenarioIn
from loadwatch.services.template_service import ScenarioTemplateService
from tests.conftest import FakeDns, auth_headers, register
from tests.test_auth_api import assert_error
from tests.test_scenarios_api import HOST, add_site

URL = "/api/v1/scenario-templates"
IDS = {"quick_check", "normal_day", "gradual_growth", "find_ceiling", "login_flow", "api_health"}


@pytest.fixture
def api(make_client: Callable[..., TestClient], fake_dns: FakeDns) -> TestClient:
    fake_dns.records[HOST] = ["127.0.0.1"]
    return make_client(allow_private_targets=True)


@pytest.fixture
def owner(api: TestClient) -> dict[str, str]:
    return auth_headers(register(api, "owner@example.com")["access_token"])


def peak_rate(profile: dict[str, Any]) -> float:
    """Наибольшая частота профиля из ответа API."""
    if profile["type"] == "constant":
        return float(profile["rate"])
    if profile["type"] == "ramp_up":
        return float(profile["end_rate"])
    return float(profile["start_rate"] + profile["step_rate"] * (profile["max_steps"] - 1))


def total_duration(profile: dict[str, Any]) -> float:
    if profile["type"] == "constant":
        return float(profile["duration_sec"])
    if profile["type"] == "ramp_up":
        return float(profile["ramp_sec"] + profile["hold_sec"])
    return float(profile["step_duration_sec"] * profile["max_steps"])


def test_templates_require_auth(api: TestClient) -> None:
    assert_error(api.get(URL), 401, "not_authenticated")


def test_returns_all_templates(api: TestClient, owner: dict[str, str]) -> None:
    response = api.get(URL, headers=owner)
    assert response.status_code == 200
    items = response.json()
    assert {item["id"] for item in items} == IDS
    flags = {item["id"]: item["needs_editing"] for item in items}
    assert {key for key, value in flags.items() if value} == {"login_flow", "api_health"}


def test_template_values(api: TestClient, owner: dict[str, str]) -> None:
    items = {item["id"]: item["scenario"] for item in api.get(URL, headers=owner).json()}
    assert items["quick_check"]["load_profile"] == {
        "type": "constant",
        "rate": 2,
        "duration_sec": 30,
    }
    assert items["quick_check"]["slo_p95_ms"] == 1000
    assert items["quick_check"]["slo_max_error_rate"] == 0.01
    assert items["quick_check"]["flow"][0]["path"] == "/"
    assert items["quick_check"]["flow"][0]["expected_status"] == ["200"]
    assert items["gradual_growth"]["load_profile"]["end_rate"] == 30
    ceiling = items["find_ceiling"]["load_profile"]
    assert (ceiling["start_rate"], ceiling["step_rate"], ceiling["max_steps"]) == (10, 10, 5)
    assert ceiling["step_duration_sec"] == 20
    assert ceiling["max_error_rate"] == 0.05
    login = items["login_flow"]["flow"]
    assert [step["path"] for step in login] == ["/", "/login", "/account"]
    assert "{{secret.PASSWORD}}" in str(login[1]["body"])


def test_every_template_creates_scenario(api: TestClient, owner: dict[str, str]) -> None:
    site_id = add_site(api, owner)
    for item in api.get(URL, headers=owner).json():
        response = api.post(
            f"/api/v1/sites/{site_id}/scenarios", json=item["scenario"], headers=owner
        )
        assert response.status_code == 201, (item["id"], response.text)


@pytest.mark.parametrize("profile", list(ResourceProfile))
def test_valid_under_each_resource_profile(
    make_settings: Callable[..., Settings], profile: ResourceProfile
) -> None:
    settings = make_settings(resource_profile=profile)
    items = ScenarioTemplateService(settings).list_templates()
    assert {item.id for item in items} == IDS
    for item in items:
        ScenarioIn.model_validate(item.scenario.model_dump())
        dumped = item.scenario.load_profile.model_dump()
        assert peak_rate(dumped) <= settings.max_rps
        assert total_duration(dumped) <= settings.max_duration_sec


def test_templates_are_clamped_by_lowered_limits(
    make_client: Callable[..., TestClient], fake_dns: FakeDns
) -> None:
    fake_dns.records[HOST] = ["127.0.0.1"]
    api = make_client(allow_private_targets=True, max_rps=5, max_duration_sec=20)
    owner = auth_headers(register(api, "owner@example.com")["access_token"])
    site_id = add_site(api, owner)
    items = api.get(URL, headers=owner).json()
    assert len(items) == len(IDS)
    for item in items:
        profile = item["scenario"]["load_profile"]
        assert peak_rate(profile) <= 5, item["id"]
        assert total_duration(profile) <= 20, item["id"]
        response = api.post(
            f"/api/v1/sites/{site_id}/scenarios", json=item["scenario"], headers=owner
        )
        assert response.status_code == 201, (item["id"], response.text)


def test_step_template_never_goes_below_schema_minimum(
    make_client: Callable[..., TestClient], fake_dns: FakeDns
) -> None:
    fake_dns.records[HOST] = ["127.0.0.1"]
    # Лимит длительности ниже минимума схемы для ступени (5 секунд).
    api = make_client(allow_private_targets=True, max_duration_sec=3)
    owner = auth_headers(register(api, "owner@example.com")["access_token"])
    site_id = add_site(api, owner)
    step_items = [
        item
        for item in api.get(URL, headers=owner).json()
        if item["scenario"]["load_profile"]["type"] == "step"
    ]
    assert step_items
    for item in step_items:
        assert item["scenario"]["load_profile"]["step_duration_sec"] == 5, item["id"]
        response = api.post(
            f"/api/v1/sites/{site_id}/scenarios", json=item["scenario"], headers=owner
        )
        assert response.status_code == 201, (item["id"], response.text)
