"""POST /scenarios/effective-profile: профиль после лимитов сервера без сохранения."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import auth_headers, register
from tests.test_auth_api import assert_error

URL = "/api/v1/scenarios/effective-profile"


@pytest.fixture
def api(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client(max_rps=150, max_duration_sec=120)


@pytest.fixture
def owner(api: TestClient) -> dict[str, str]:
    return auth_headers(register(api, "owner@example.com")["access_token"])


def ask(api: TestClient, owner: dict[str, str], profile: dict[str, Any]) -> dict[str, Any]:
    response = api.post(URL, json={"load_profile": profile}, headers=owner)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_step_profile_is_clamped(api: TestClient, owner: dict[str, str]) -> None:
    body = ask(
        api,
        owner,
        {
            "type": "step",
            "start_rate": 10,
            "step_rate": 10,
            "step_duration_sec": 20,
            "max_steps": 10,
        },
    )
    assert body["effective_load_profile"]["max_steps"] == 6
    assert body["clamped"] == [{"field": "max_steps", "requested": 10.0, "effective": 6.0}]


def test_constant_profile_is_clamped(api: TestClient, owner: dict[str, str]) -> None:
    body = ask(api, owner, {"type": "constant", "rate": 400, "duration_sec": 600})
    assert body["effective_load_profile"] == {
        "type": "constant",
        "rate": 150.0,
        "duration_sec": 120.0,
    }
    assert {c["field"]: (c["requested"], c["effective"]) for c in body["clamped"]} == {
        "rate": (400.0, 150.0),
        "duration_sec": (600.0, 120.0),
    }


def test_ramp_up_profile_is_clamped(api: TestClient, owner: dict[str, str]) -> None:
    body = ask(
        api,
        owner,
        {"type": "ramp_up", "start_rate": 1, "end_rate": 500, "ramp_sec": 100, "hold_sec": 100},
    )
    effective = body["effective_load_profile"]
    assert effective["end_rate"] == 150.0
    assert effective["hold_sec"] == 20.0
    assert {c["field"] for c in body["clamped"]} == {"end_rate", "hold_sec"}


def test_nothing_clamped(api: TestClient, owner: dict[str, str]) -> None:
    body = ask(api, owner, {"type": "constant", "rate": 5, "duration_sec": 30})
    assert body["clamped"] == []
    assert body["effective_load_profile"]["rate"] == 5.0


def test_invalid_profile_is_rejected(api: TestClient, owner: dict[str, str]) -> None:
    response = api.post(URL, json={"load_profile": {"type": "constant", "rate": -1}}, headers=owner)
    assert response.status_code == 422
    response = api.post(URL, json={"load_profile": {"type": "wave"}}, headers=owner)
    assert response.status_code == 422


def test_requires_authentication(api: TestClient) -> None:
    response = api.post(
        URL, json={"load_profile": {"type": "constant", "rate": 5, "duration_sec": 30}}
    )
    assert_error(response, 401, "not_authenticated")


def test_rate_limited(api: TestClient, owner: dict[str, str]) -> None:
    profile = {"type": "constant", "rate": 5, "duration_sec": 30}
    codes = {
        api.post(URL, json={"load_profile": profile}, headers=owner).status_code for _ in range(62)
    }
    assert 429 in codes
