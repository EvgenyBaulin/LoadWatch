"""Подключение Telegram по ссылке: бот, коды, опрос обновлений, защита токена."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text

from loadwatch.db import utcnow
from loadwatch.models import TelegramLink
from loadwatch.services.telegram_link_service import ADVISORY_LOCK_KEY, hash_code
from tests.conftest import auth_headers, register

TOKEN = "123456:SECRET-TOKEN-VALUE"
BASE = f"https://api.telegram.org/bot{TOKEN}"
URL = "/api/v1/channels/telegram"
RU_REPLY = "Чат подключён к LoadWatch"
ID_RU = "ID этого чата: <code>555</code>"


@pytest.fixture
def api(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client(telegram_bot_token=TOKEN)


@pytest.fixture
def owner(api: TestClient) -> dict[str, str]:
    return auth_headers(register(api, "owner@example.com")["access_token"])


@pytest.fixture
def stranger(api: TestClient) -> dict[str, str]:
    return auth_headers(register(api, "stranger@example.com")["access_token"])


class Bot:
    """Подменный Bot API: очередь обновлений и журнал отправленных сообщений."""

    def __init__(self, router: respx.MockRouter) -> None:
        self.router = router
        self.updates: list[dict[str, Any]] = []
        self.sent: list[dict[str, Any]] = []
        self.offsets: list[Any] = []
        self.get_me = router.post(f"{BASE}/getMe").mock(
            return_value=httpx.Response(
                200, json={"ok": True, "result": {"username": "LoadWatchBot", "first_name": "LW"}}
            )
        )
        self.get_updates = router.post(f"{BASE}/getUpdates").mock(side_effect=self._updates)
        self.send_message = router.post(f"{BASE}/sendMessage").mock(side_effect=self._send)

    def _updates(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.offsets.append(body)
        offset = body.get("offset", 0)
        fresh = [u for u in self.updates if u["update_id"] >= offset]
        return httpx.Response(200, json={"ok": True, "result": fresh})

    def _send(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {}})

    def message(
        self,
        update_id: int,
        text_: str,
        *,
        chat: dict[str, Any] | None = None,
        language: str = "ru",
    ) -> None:
        self.updates.append(
            {
                "update_id": update_id,
                "message": {
                    "text": text_,
                    "from": {"id": 7, "language_code": language},
                    "chat": chat
                    or {"id": 555, "type": "private", "first_name": "Ann", "last_name": "Lee"},
                },
            }
        )


@pytest.fixture
def bot() -> Iterator[Bot]:
    with respx.mock(assert_all_called=False) as router:
        yield Bot(router)


def create(api: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = api.post(f"{URL}/links", headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def status(api: TestClient, headers: dict[str, str], code: str) -> httpx.Response:
    return api.post(f"{URL}/links/status", json={"code": code}, headers=headers)  # type: ignore[no-any-return]


# --- бот -------------------------------------------------------------------------


def test_bot_not_configured(make_client: Callable[..., TestClient]) -> None:
    client = make_client()
    headers = auth_headers(register(client)["access_token"])
    assert client.get(f"{URL}/bot", headers=headers).json() == {
        "configured": False,
        "username": None,
        "name": None,
        "link": None,
    }
    response = client.post(f"{URL}/links", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "telegram_not_configured"


def test_bot_info_is_cached(api: TestClient, owner: dict[str, str], bot: Bot) -> None:
    for _ in range(3):
        assert api.get(f"{URL}/bot", headers=owner).json() == {
            "configured": True,
            "username": "LoadWatchBot",
            "name": "LW",
            "link": "https://t.me/LoadWatchBot",
        }
    assert bot.get_me.call_count == 1


def test_bot_info_when_get_me_fails(api: TestClient, owner: dict[str, str], bot: Bot) -> None:
    bot.get_me.mock(return_value=httpx.Response(502))
    assert api.get(f"{URL}/bot", headers=owner).json() == {
        "configured": True,
        "username": None,
        "name": None,
        "link": None,
    }
    response = api.post(f"{URL}/links", headers=owner)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "telegram_unavailable"


def test_endpoints_need_authentication(api: TestClient) -> None:
    assert api.get(f"{URL}/bot").status_code == 401
    assert api.post(f"{URL}/links").status_code == 401
    assert api.post(f"{URL}/links/status", json={"code": "abc"}).status_code == 401


# --- создание кода ---------------------------------------------------------------


def test_create_link_shape_and_hash_storage(
    api: TestClient, owner: dict[str, str], bot: Bot, clean_database: str
) -> None:
    link = create(api, owner)
    code = link["code"]
    assert len(code) >= 22
    assert all(c.isalnum() or c in "_-" for c in code)
    assert link["deep_link"] == f"https://t.me/LoadWatchBot?start={code}"
    assert link["group_command"] == f"/start@LoadWatchBot {code}"
    assert link["expires_at"]
    engine = create_engine(clean_database)
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT code_hash FROM telegram_links")).scalars().all()
        dump = " ".join(
            str(v) for row in connection.execute(text("SELECT * FROM telegram_links")) for v in row
        )
    engine.dispose()
    assert rows == [hash_code(code)]
    assert code not in dump


def test_at_most_five_active_links(api: TestClient, owner: dict[str, str], bot: Bot) -> None:
    codes = [create(api, owner)["code"] for _ in range(7)]
    statuses = [status(api, owner, code).json()["status"] for code in codes]
    assert statuses == ["expired", "expired"] + ["pending"] * 5


def test_create_cleans_old_expired_links(api: TestClient, owner: dict[str, str], bot: Bot) -> None:
    old = create(api, owner)["code"]
    factory = api.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as session:
        row = session.scalar(select(TelegramLink))
        row.expires_at = utcnow() - timedelta(days=2)
        session.commit()
    create(api, owner)
    assert status(api, owner, old).status_code == 404


def test_create_rate_limit(make_client: Callable[..., TestClient], bot: Bot) -> None:
    client = make_client(telegram_bot_token=TOKEN, telegram_link_create_rate_limit_per_minute=10)
    headers = auth_headers(register(client)["access_token"])
    for _ in range(10):
        assert client.post(f"{URL}/links", headers=headers).status_code == 201
    blocked = client.post(f"{URL}/links", headers=headers)
    assert blocked.status_code == 429
    assert blocked.headers["Retry-After"]
    assert blocked.json()["error"]["code"] == "rate_limited"


def test_status_rate_limit(make_client: Callable[..., TestClient], bot: Bot) -> None:
    client = make_client(telegram_bot_token=TOKEN, telegram_link_status_rate_limit_per_minute=3)
    headers = auth_headers(register(client)["access_token"])
    code = create(client, headers)["code"]
    for _ in range(3):
        assert status(client, headers, code).status_code == 200
    blocked = status(client, headers, code)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


# --- статус и опрос -------------------------------------------------------------


def test_pending_then_linked_in_private_chat(
    api: TestClient, owner: dict[str, str], bot: Bot
) -> None:
    code = create(api, owner)["code"]
    assert status(api, owner, code).json() == {
        "status": "pending",
        "chat_id": None,
        "chat_title": None,
        "chat_type": None,
    }
    bot.message(10, f"/start {code}")
    assert status(api, owner, code).json() == {
        "status": "linked",
        "chat_id": "555",
        "chat_title": "Ann Lee",
        "chat_type": "private",
    }
    assert [m["chat_id"] for m in bot.sent] == ["555"]
    assert RU_REPLY in bot.sent[0]["text"] and "<code>555</code>" in bot.sent[0]["text"]
    assert bot.offsets[0]["timeout"] == 0 and bot.offsets[0]["limit"] == 100
    assert bot.offsets[0]["allowed_updates"] == ["message", "my_chat_member"]
    # Связанный код остаётся читаемым и опрос больше не запускается.
    calls = bot.get_updates.call_count
    assert status(api, owner, code).json()["status"] == "linked"
    assert bot.get_updates.call_count == calls


def test_linked_in_group_with_addressed_command(
    api: TestClient, owner: dict[str, str], bot: Bot
) -> None:
    code = create(api, owner)["code"]
    group = {"id": -100123, "type": "supergroup", "title": "Ops " + "x" * 200}
    bot.message(11, f"/START@loadwatchbot {code}", chat=group, language="en")
    body = status(api, owner, code).json()
    assert body["status"] == "linked"
    assert body["chat_id"] == "-100123"
    assert body["chat_type"] == "supergroup"
    assert body["chat_title"].startswith("Ops ") and len(body["chat_title"]) == 100
    assert "connected to LoadWatch" in bot.sent[0]["text"]
    assert "<code>-100123</code>" in bot.sent[0]["text"]


def test_private_chat_title_falls_back_to_username(
    api: TestClient, owner: dict[str, str], bot: Bot
) -> None:
    code = create(api, owner)["code"]
    bot.message(12, f"/start {code}", chat={"id": 9, "type": "private", "username": "ann"})
    assert status(api, owner, code).json()["chat_title"] == "@ann"


def test_command_for_another_bot_is_ignored(
    api: TestClient, owner: dict[str, str], bot: Bot
) -> None:
    code = create(api, owner)["code"]
    bot.message(13, f"/start@OtherBot {code}")
    assert status(api, owner, code).json()["status"] == "pending"
    assert bot.sent == []


def test_expired_code(api: TestClient, owner: dict[str, str], bot: Bot) -> None:
    code = create(api, owner)["code"]
    factory = api.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as session:
        row = session.scalar(select(TelegramLink))
        row.expires_at = utcnow() - timedelta(seconds=1)
        session.commit()
    bot.message(14, f"/start {code}")
    assert status(api, owner, code).json()["status"] == "expired"
    assert bot.get_updates.call_count == 0

    # Просроченный код не привязывает чат: чужой опрос ответит подсказкой.
    other = create(api, owner)["code"]
    assert status(api, owner, other).json()["status"] == "pending"
    assert ID_RU in bot.sent[-1]["text"]
    with factory() as session:
        assert session.scalar(select(TelegramLink).where(TelegramLink.chat_id.is_not(None))) is None


def test_unknown_code_and_id_commands_get_chat_id_once(
    api: TestClient, owner: dict[str, str], bot: Bot
) -> None:
    code = create(api, owner)["code"]
    bot.message(20, "/start wrong-code")
    bot.message(21, "/start")
    bot.message(22, "hello there")  # не команда: молча игнорируется
    bot.message(23, "/startfoo " + code)  # не /start
    bot.message(24, "/id")
    bot.message(25, "/help@LoadWatchBot")
    assert status(api, owner, code).json()["status"] == "pending"
    assert len(bot.sent) == 4
    assert all(ID_RU in m["text"] and m["parse_mode"] == "HTML" for m in bot.sent)
    assert all("https://" not in m["text"] for m in bot.sent)  # локальный адрес сайта не показываем
    status(api, owner, code)  # повторный опрос не отвечает второй раз
    assert len(bot.sent) == 4


def test_foreign_user_gets_404_and_cannot_see_chat(
    api: TestClient, owner: dict[str, str], stranger: dict[str, str], bot: Bot
) -> None:
    code = create(api, owner)["code"]
    bot.message(30, f"/start {code}")
    response = status(api, stranger, code)
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert "555" not in response.text
    assert status(api, owner, "no-such-code").status_code == 404


def test_cursor_advances_and_update_not_processed_twice(
    api: TestClient, owner: dict[str, str], bot: Bot
) -> None:
    first = create(api, owner)["code"]
    bot.message(40, "/start nonsense")
    assert status(api, owner, first).json()["status"] == "pending"
    assert len(bot.sent) == 1
    second = create(api, owner)["code"]
    assert status(api, owner, second).json()["status"] == "pending"
    assert bot.offsets[-1]["offset"] == 41
    assert len(bot.sent) == 1  # старое обновление не обработано повторно


def test_get_updates_conflict_keeps_pending(
    api: TestClient, owner: dict[str, str], bot: Bot, caplog: pytest.LogCaptureFixture
) -> None:
    code = create(api, owner)["code"]
    bot.get_updates.mock(
        return_value=httpx.Response(409, json={"ok": False, "description": "Conflict: webhook"})
    )
    with caplog.at_level(logging.WARNING):
        response = status(api, owner, code)
    assert response.status_code == 200 and response.json()["status"] == "pending"
    assert "a webhook is set on this bot" in caplog.text and TOKEN not in caplog.text


def test_network_error_keeps_pending(api: TestClient, owner: dict[str, str], bot: Bot) -> None:
    code = create(api, owner)["code"]
    bot.get_updates.mock(side_effect=httpx.ConnectError("boom " + TOKEN))
    response = status(api, owner, code)
    assert response.status_code == 200 and response.json()["status"] == "pending"
    assert TOKEN not in response.text


def test_send_message_failure_does_not_undo_link(
    api: TestClient, owner: dict[str, str], bot: Bot
) -> None:
    code = create(api, owner)["code"]
    bot.message(50, f"/start {code}")
    bot.send_message.mock(return_value=httpx.Response(403, json={"description": "blocked"}))
    assert status(api, owner, code).json()["status"] == "linked"


def test_advisory_lock_held_elsewhere_skips_pull(
    api: TestClient, owner: dict[str, str], bot: Bot, clean_database: str
) -> None:
    code = create(api, owner)["code"]
    bot.message(60, f"/start {code}")
    engine = create_engine(clean_database)
    with engine.connect() as holder:
        holder.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": ADVISORY_LOCK_KEY})
        assert status(api, owner, code).json()["status"] == "pending"
        assert bot.get_updates.call_count == 0
        holder.rollback()
    assert status(api, owner, code).json()["status"] == "linked"
    engine.dispose()


def test_token_never_logged(
    api: TestClient, owner: dict[str, str], bot: Bot, caplog: pytest.LogCaptureFixture
) -> None:
    code = create(api, owner)["code"]
    bot.message(70, f"/start {code}")
    # Логгер httpx включён явно: на INFO он пишет полный URL запроса, а в нём токен.
    with caplog.at_level(logging.DEBUG), caplog.at_level(logging.INFO, logger="httpx"):
        assert status(api, owner, code).json()["status"] == "linked"
        api.get(f"{URL}/bot", headers=owner)
    assert bot.get_updates.call_count == 1 and bot.send_message.call_count == 1
    assert TOKEN not in caplog.text
    assert "SECRET-TOKEN" not in caplog.text


# --- вебхук ----------------------------------------------------------------------

SITE = "https://lw.example.com"
HOOK = "/api/v1/telegram/webhook"
SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


def webhook_secret() -> str:
    import hashlib
    import hmac

    return hmac.new(TOKEN.encode(), b"loadwatch-telegram-webhook", hashlib.sha256).hexdigest()


def hook_update(
    update_id: int, text_: str, chat_id: int = 555, language: str = "ru"
) -> dict[str, Any]:
    return {
        "update_id": update_id,
        "message": {
            "text": text_,
            "from": {"id": 7, "language_code": language},
            "chat": {"id": chat_id, "type": "private", "first_name": "Ann"},
        },
    }


@pytest.fixture
def hook_api(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client(telegram_bot_token=TOKEN, public_base_url=SITE)


@pytest.fixture
def hook_owner(hook_api: TestClient) -> dict[str, str]:
    return auth_headers(register(hook_api, "hook@example.com")["access_token"])


def post_hook(
    client: TestClient, update: dict[str, Any], secret: str | None = None
) -> httpx.Response:
    headers = {SECRET_HEADER: secret if secret is not None else webhook_secret()}
    return client.post(HOOK, json=update, headers=headers)  # type: ignore[no-any-return]


def test_webhook_links_chat_and_replies_with_chat_id(
    hook_api: TestClient,
    hook_owner: dict[str, str],
    bot: Bot,
    caplog: pytest.LogCaptureFixture,
) -> None:
    code = create(hook_api, hook_owner)["code"]
    with caplog.at_level(logging.DEBUG), caplog.at_level(logging.INFO, logger="httpx"):
        response = post_hook(hook_api, hook_update(1, f"/start {code}"))
    assert response.json() == {"ok": True}
    assert TOKEN not in caplog.text and webhook_secret() not in caplog.text
    assert bot.sent[0]["chat_id"] == "555"
    assert "<code>555</code>" in bot.sent[0]["text"]
    assert bot.sent[0]["parse_mode"] == "HTML"
    assert status(hook_api, hook_owner, code).json()["status"] == "linked"
    assert bot.get_updates.call_count == 0  # в режиме вебхука getUpdates не вызывается


def test_webhook_bare_start_negative_id_and_site_link(hook_api: TestClient, bot: Bot) -> None:
    post_hook(hook_api, hook_update(2, "/start", chat_id=-1001234567, language="en"))
    text_ = bot.sent[0]["text"]
    assert "ID of this chat: <code>-1001234567</code>" in text_
    assert text_.endswith("\n" + SITE)
    post_hook(hook_api, hook_update(3, "/help", chat_id=42))
    assert "ID этого чата: <code>42</code>" in bot.sent[1]["text"]
    assert bot.sent[1]["text"].endswith("\n" + SITE)
    post_hook(hook_api, hook_update(4, "just text"))
    assert len(bot.sent) == 2


def test_webhook_rejects_wrong_secret(hook_api: TestClient, bot: Bot) -> None:
    for headers in ({}, {SECRET_HEADER: "nope"}):
        response = hook_api.post(HOOK, json=hook_update(5, "/start"), headers=headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "invalid_webhook_secret"
    assert bot.sent == []


def test_webhook_duplicate_update_processed_once(hook_api: TestClient, bot: Bot) -> None:
    update = hook_update(10, "/start")
    post_hook(hook_api, update)
    post_hook(hook_api, update)
    post_hook(hook_api, hook_update(11, "/start"))
    assert len(bot.sent) == 2
    # Telegram после недели тишины выбирает update_id заново: меньший номер — не дубль.
    post_hook(hook_api, hook_update(3, "/start"))
    assert len(bot.sent) == 3
    post_hook(hook_api, hook_update(3, "/start"))
    assert len(bot.sent) == 3


def test_webhook_oversized_body_rejected(hook_api: TestClient, bot: Bot) -> None:
    big = hook_update(20, "/start" + " " * 70_000)
    response = post_hook(hook_api, big)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert bot.sent == []


def test_webhook_garbage_body_still_200(hook_api: TestClient, bot: Bot) -> None:
    response = hook_api.post(HOOK, content=b"not json", headers={SECRET_HEADER: webhook_secret()})
    assert response.status_code == 200


def test_webhook_unavailable_without_token(client: TestClient) -> None:
    response = client.post(HOOK, json={}, headers={SECRET_HEADER: "x"})
    assert response.status_code == 403  # как и при неверном секрете: наличие бота не раскрывается
    assert response.json()["error"]["code"] == "invalid_webhook_secret"


def test_webhook_not_in_openapi(hook_api: TestClient) -> None:
    assert HOOK not in hook_api.get("/api/v1/openapi.json").json()["paths"]


def test_webhook_reply_flood_is_limited(hook_api: TestClient, bot: Bot) -> None:
    for i in range(70):
        post_hook(hook_api, hook_update(100 + i, "/start"))
    assert len(bot.sent) == 60


def test_webhook_reply_failure_is_not_an_error(hook_api: TestClient, bot: Bot) -> None:
    bot.send_message.mock(return_value=httpx.Response(500))
    assert post_hook(hook_api, hook_update(30, "/start")).status_code == 200


def test_webhook_mode_depends_on_https(make_client: Callable[..., TestClient], bot: Bot) -> None:
    http_only = make_client(telegram_bot_token=TOKEN, public_base_url="http://example.com")
    assert http_only.app.state.telegram_bot.webhook_mode is False  # type: ignore[attr-defined]
    no_token = make_client(public_base_url=SITE)
    assert no_token.app.state.telegram_bot.webhook_mode is False  # type: ignore[attr-defined]


# --- регистрация вебхука при запуске ---------------------------------------------


def hook_routes(router: respx.MockRouter, current_url: str) -> tuple[Any, Any, Any]:
    info = router.post(f"{BASE}/getWebhookInfo").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": {"url": current_url}})
    )
    setter = router.post(f"{BASE}/setWebhook").mock(
        return_value=httpx.Response(200, json={"ok": True, "result": True})
    )
    return info, setter, router


def test_registration_sets_webhook_when_different(
    hook_api: TestClient, bot: Bot, caplog: pytest.LogCaptureFixture
) -> None:
    router = bot.router
    _, setter, _ = hook_routes(router, "")
    with caplog.at_level(logging.DEBUG), caplog.at_level(logging.INFO, logger="httpx"):
        hook_api.app.state.telegram_bot.register_webhook()  # type: ignore[attr-defined]
    body = json.loads(setter.calls.last.request.content)
    assert body == {
        "url": SITE + HOOK,
        "secret_token": webhook_secret(),
        "allowed_updates": ["message", "my_chat_member"],
        "drop_pending_updates": False,
        "max_connections": 1,
    }
    assert TOKEN not in caplog.text and webhook_secret() not in caplog.text


def test_registration_always_sets_webhook_even_when_url_matches(
    hook_api: TestClient, bot: Bot
) -> None:
    # После перевыпуска токена адрес тот же, а секрет другой: setWebhook нужен всегда.
    _, setter, _ = hook_routes(bot.router, SITE + HOOK)
    hook_api.app.state.telegram_bot.register_webhook()  # type: ignore[attr-defined]
    assert setter.call_count == 1


def test_registration_survives_bot_api_error(
    hook_api: TestClient, bot: Bot, caplog: pytest.LogCaptureFixture
) -> None:
    router = bot.router
    router.post(f"{BASE}/setWebhook").mock(side_effect=httpx.ConnectError(TOKEN))
    with caplog.at_level(logging.DEBUG):
        hook_api.app.state.telegram_bot.register_webhook()  # type: ignore[attr-defined]
    assert "registration failed" in caplog.text and TOKEN not in caplog.text


def test_startup_registers_webhook_in_background(
    make_client: Callable[..., TestClient], bot: Bot
) -> None:
    import time

    router = bot.router
    _, setter, _ = hook_routes(router, "")
    client = make_client(telegram_bot_token=TOKEN, public_base_url=SITE)
    with client:
        for _ in range(50):
            if setter.call_count:
                break
            time.sleep(0.05)
    assert setter.call_count == 1


def test_startup_does_not_register_in_polling_mode(
    make_client: Callable[..., TestClient], bot: Bot
) -> None:
    router = bot.router
    info, setter, _ = hook_routes(router, "")
    with make_client(telegram_bot_token=TOKEN):
        pass
    assert info.call_count == 0 and setter.call_count == 0


# --- регистрация: повторы ---------------------------------------------------------


def test_registration_retries_with_backoff(hook_api: TestClient, bot: Bot) -> None:
    setter = bot.router.post(f"{BASE}/setWebhook").mock(
        side_effect=[
            httpx.Response(502),
            httpx.Response(502),
            httpx.Response(200, json={"ok": True, "result": True}),
        ]
    )
    pauses: list[float] = []
    ok = hook_api.app.state.telegram_bot.register_webhook_with_retry(  # type: ignore[attr-defined]
        sleep=pauses.append
    )
    assert ok and setter.call_count == 3
    assert pauses == [2.0, 5.0]


def test_registration_gives_up_after_all_delays(hook_api: TestClient, bot: Bot) -> None:
    setter = bot.router.post(f"{BASE}/setWebhook").mock(return_value=httpx.Response(502))
    pauses: list[float] = []
    ok = hook_api.app.state.telegram_bot.register_webhook_with_retry(  # type: ignore[attr-defined]
        sleep=pauses.append
    )
    assert not ok and pauses == [2.0, 5.0, 15.0, 30.0, 60.0] and setter.call_count == 6


def test_bot_info_retries_failed_registration_once_a_minute(
    make_client: Callable[..., TestClient], bot: Bot
) -> None:
    import time

    from loadwatch.notifications.telegram_api import TelegramBotApi

    setter = bot.router.post(f"{BASE}/setWebhook").mock(return_value=httpx.Response(502))
    client = make_client(telegram_bot_token=TOKEN, public_base_url=SITE)
    api: TelegramBotApi = client.app.state.telegram_bot  # type: ignore[attr-defined]
    now = [1000.0]
    api._clock = lambda: now[0]
    assert not api.register_webhook()
    assert setter.call_count == 1
    api.bot_info()  # с прошлой попытки прошло меньше минуты
    time.sleep(0.2)
    assert setter.call_count == 1
    now[0] += 61
    setter.mock(return_value=httpx.Response(200, json={"ok": True, "result": True}))
    api.bot_info()
    for _ in range(50):
        if setter.call_count == 2:
            break
        time.sleep(0.05)
    assert setter.call_count == 2
    api.bot_info()
    now[0] += 61
    api.bot_info()  # прошлая попытка удалась — больше не пробуем
    time.sleep(0.2)
    assert setter.call_count == 2


# --- опрос: курсор, яд, порядок отправки ------------------------------------------


def test_polling_stale_cursor_drops_offset(
    api: TestClient, owner: dict[str, str], bot: Bot, clean_database: str
) -> None:
    code = create(api, owner)["code"]
    bot.message(900, "/start nothing")
    status(api, owner, code)
    status(api, owner, code)
    assert bot.offsets[-1]["offset"] == 901
    engine = create_engine(clean_database)
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE telegram_update_cursors SET updated_at = now() - interval '7 days'")
        )
    engine.dispose()
    bot.updates.clear()
    bot.message(5, "/id")  # после тишины Telegram выбрал меньший update_id
    status(api, owner, code)
    assert "offset" not in bot.offsets[-1]
    assert any(m["chat_id"] == "555" for m in bot.sent[1:])
    status(api, owner, code)
    assert bot.offsets[-1]["offset"] == 6


def test_poison_update_does_not_block_batch(
    api: TestClient,
    owner: dict[str, str],
    bot: Bot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from loadwatch.repositories.telegram_repository import TelegramRepository

    code = create(api, owner)["code"]
    real = TelegramRepository.get_open_by_hash

    def broken(self: TelegramRepository, code_hash: str, now: Any) -> Any:
        if code_hash == hash_code("poison"):
            self._session.execute(text("SELECT 1/0"))  # настоящая ошибка БД внутри savepoint
        return real(self, code_hash, now)

    monkeypatch.setattr(TelegramRepository, "get_open_by_hash", broken)
    bot.message(80, "/start poison")
    bot.message(81, f"/start {code}")
    assert status(api, owner, code).json()["status"] == "linked"
    calls = bot.get_updates.call_count
    status(api, owner, code)
    assert bot.get_updates.call_count == calls  # уже связан; курсор ушёл дальше яда
    code2 = create(api, owner)["code"]
    status(api, owner, code2)
    assert bot.offsets[-1]["offset"] == 82


def test_control_characters_are_stripped_from_titles(
    api: TestClient, owner: dict[str, str], bot: Bot
) -> None:
    code = create(api, owner)["code"]
    group = {"id": -5, "type": "group", "title": "Ops\x00 te\x07am"}
    bot.message(82, f"/start {code}", chat=group)
    assert status(api, owner, code).json()["chat_title"] == "Ops team"


def test_replies_are_sent_after_commit(
    api: TestClient, owner: dict[str, str], bot: Bot, clean_database: str
) -> None:
    code = create(api, owner)["code"]
    bot.message(90, f"/start {code}")
    seen: list[str | None] = []
    engine = create_engine(clean_database)

    def spy(request: httpx.Request) -> httpx.Response:
        with engine.connect() as connection:  # другое соединение видит только зафиксированное
            seen.append(connection.execute(text("SELECT chat_id FROM telegram_links")).scalar())
        return httpx.Response(200, json={"ok": True, "result": {}})

    bot.send_message.mock(side_effect=spy)
    assert status(api, owner, code).json()["status"] == "linked"
    engine.dispose()
    assert seen == ["555"]


def test_replies_per_pull_are_capped(
    api: TestClient, owner: dict[str, str], bot: Bot, caplog: pytest.LogCaptureFixture
) -> None:
    code = create(api, owner)["code"]
    for i in range(30):
        bot.message(200 + i, "/id", chat={"id": 1000 + i, "type": "private"})
    with caplog.at_level(logging.WARNING):
        status(api, owner, code)
    assert len(bot.sent) == 20
    assert caplog.text.count("replies capped") == 1


def test_command_for_named_bot_ignored_when_username_unknown(
    api: TestClient, owner: dict[str, str], bot: Bot
) -> None:
    bot.get_me.mock(return_value=httpx.Response(502))
    code_holder = {"code": "x" * 24}
    bot.message(95, f"/start@LoadWatchBot {code_holder['code']}")
    bot.message(96, "/id")  # без адресата — отвечаем
    response = api.post(f"{URL}/links/status", json={"code": "x"}, headers=owner)
    assert response.status_code == 404  # кода нет, но опрос не нужен для проверки ниже
    from loadwatch.services.telegram_link_service import TelegramLinkService

    factory = api.app.state.session_factory  # type: ignore[attr-defined]
    with factory() as session:
        TelegramLinkService(
            session,
            api.app.state.settings,  # type: ignore[attr-defined]
            api.app.state.telegram_bot,  # type: ignore[attr-defined]
        ).pull_updates()
    assert [m["chat_id"] for m in bot.sent] == ["555"]
    assert "<code>555</code>" in bot.sent[0]["text"]


def test_status_post_foreign_user_and_body_validation(
    api: TestClient, owner: dict[str, str], stranger: dict[str, str], bot: Bot
) -> None:
    code = create(api, owner)["code"]
    assert status(api, stranger, code).status_code == 404
    assert api.post(f"{URL}/links/status", json={}, headers=owner).status_code == 422
    assert api.get(f"{URL}/links/{code}", headers=owner).status_code in (404, 405)
