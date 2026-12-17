"""Клиент Bot API Telegram для подключения чатов по ссылке.

Токен бота входит в путь URL (``/bot<token>/метод``), поэтому он не должен попасть ни в логи
(httpx пишет URL запроса на уровне INFO), ни в тексты исключений и ответы API.
Хост фиксирован: адреса, заданного пользователем, здесь нет.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from loadwatch.api.rate_limit import SlidingWindowRateLimiter
from loadwatch.config import Settings
from loadwatch.errors import RateLimitedError

API_BASE = "https://api.telegram.org"
HTTP_TIMEOUT_SEC = 5.0
HTTP_CONNECT_TIMEOUT_SEC = 3.0
REGISTER_RETRY_DELAYS_SEC = (2.0, 5.0, 15.0, 30.0, 60.0)
REGISTER_MIN_INTERVAL_SEC = 60.0
BOT_INFO_TTL_SEC = 600.0
# Неудачный getMe помнится недолго: недоступный Telegram не получает запрос на каждый вызов.
BOT_INFO_FAILURE_TTL_SEC = 30.0
WEBHOOK_PATH = "/api/v1/telegram/webhook"
WEBHOOK_SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"  # noqa: S105  # имя заголовка
WEBHOOK_SECRET_LABEL = b"loadwatch-telegram-webhook"
ALLOWED_UPDATES = ["message", "my_chat_member"]
# Не больше стольких ответов в минуту в один чат: поток /start не превратится в спам через Bot API.
REPLIES_PER_CHAT_PER_MINUTE = 60

logger = logging.getLogger(__name__)


class _BotUrlLogFilter(logging.Filter):
    """Отбрасывает записи httpx с адресом Bot API: в них виден токен бота."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Пропускает запись, если в ней нет адреса Bot API (``False`` — не выводить)."""
        return "api.telegram.org/bot" not in record.getMessage()


def install_log_filter() -> None:
    """Ставит фильтр на логгер ``httpx`` (повторный вызов безвреден)."""
    httpx_logger = logging.getLogger("httpx")
    if not any(isinstance(f, _BotUrlLogFilter) for f in httpx_logger.filters):
        httpx_logger.addFilter(_BotUrlLogFilter())


install_log_filter()


class TelegramApiError(Exception):
    """Запрос к Bot API не удался; текст не содержит токена."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class BotInfo:
    """Имя бота из ``getMe``."""

    username: str
    name: str | None


class TelegramBotApi:
    """Вызовы Bot API от имени бота сервера; токен берётся из настроек."""

    def __init__(self, settings: Settings, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._token = settings.telegram_bot_token
        self._public_base_url = settings.public_base_url.strip().rstrip("/")
        self._webhook_failed = False
        self._registering = False
        self._last_register_attempt = float("-inf")
        self._reply_limiter = SlidingWindowRateLimiter(REPLIES_PER_CHAT_PER_MINUTE)
        self._clock = clock
        self._lock = threading.Lock()
        self._info: tuple[float, BotInfo | None] | None = None  # (когда истечёт, значение)
        install_log_filter()

    @property
    def configured(self) -> bool:
        """Токен задан."""
        return self._token is not None

    @property
    def webhook_mode(self) -> bool:
        """Токен задан и публичный адрес — https: обновления приходят вебхуком, не опросом."""
        return self._token is not None and self._public_base_url.startswith("https://")

    @property
    def webhook_url(self) -> str:
        """Адрес, который регистрируется у Telegram."""
        return self._public_base_url + WEBHOOK_PATH

    @property
    def site_url(self) -> str | None:
        """Адрес сайта для ссылки в ответах бота (только https; локальный адрес бесполезен)."""
        return self._public_base_url if self._public_base_url.startswith("https://") else None

    @property
    def webhook_secret(self) -> str | None:
        """Секрет вебхука: HMAC-SHA256 (ключ — токен бота) от фиксированной метки, hex."""
        if self._token is None:
            return None
        key = self._token.get_secret_value().encode()
        return hmac.new(key, WEBHOOK_SECRET_LABEL, hashlib.sha256).hexdigest()

    def check_webhook_secret(self, header: str) -> bool:
        """Сравнивает заголовок с секретом за постоянное время."""
        secret = self.webhook_secret
        return secret is not None and hmac.compare_digest(header.encode(), secret.encode())

    def register_webhook(self) -> bool:
        """Всегда ставит вебхук (``setWebhook`` идемпотентен, а секрет мог смениться с токеном).

        Ошибки логируются без токена и не пробрасываются; ``True`` — вебхук поставлен.
        """
        secret = self.webhook_secret
        if not self.webhook_mode or secret is None:
            return True
        ok = False
        try:
            self.call(
                "setWebhook",
                {
                    "url": self.webhook_url,
                    "secret_token": secret,
                    "allowed_updates": ALLOWED_UPDATES,
                    "drop_pending_updates": False,
                    # Обновления идут по очереди: порядок и курсор сохраняются.
                    "max_connections": 1,
                },
            )
            logger.info("Telegram webhook registered")
            ok = True
        except TelegramApiError as exc:  # текст без токена
            logger.warning("Telegram webhook registration failed: %s", exc)
        except Exception as exc:  # запуск API не должен падать; текст чужого исключения не логируем
            logger.warning("Telegram webhook registration failed: %s", type(exc).__name__)
        with self._lock:
            self._webhook_failed = not ok
            self._last_register_attempt = self._clock()
        return ok

    def register_webhook_with_retry(
        self,
        delays: Sequence[float] = REGISTER_RETRY_DELAYS_SEC,
        sleep: Callable[[float], None] = time.sleep,
    ) -> bool:
        """Регистрация при запуске: при сбое повторы с нарастающей паузой."""
        if self.register_webhook():
            return True
        for delay in delays:
            sleep(delay)
            if self.register_webhook():
                return True
        return False

    def _retry_registration_in_background(self) -> None:
        """Одна попытка регистрации, если прошлая не удалась (не чаще раза в минуту)."""
        if not self.webhook_mode:
            return
        with self._lock:
            now = self._clock()
            if (
                not self._webhook_failed
                or self._registering
                or now - self._last_register_attempt < REGISTER_MIN_INTERVAL_SEC
            ):
                return
            self._registering = True

        def run() -> None:
            try:
                self.register_webhook()
            finally:
                with self._lock:
                    self._registering = False

        threading.Thread(target=run, name="telegram-webhook-retry", daemon=True).start()

    @property
    def bot_key(self) -> str | None:
        """SHA-256 числовой части токена (id бота): ключ курсора, из него токен не восстановить."""
        if self._token is None:
            return None
        bot_id = self._token.get_secret_value().split(":", 1)[0]
        return hashlib.sha256(bot_id.encode()).hexdigest()

    def call(self, method: str, payload: dict[str, Any] | None = None) -> Any:
        """Вызывает метод Bot API и возвращает ``result``; ошибки — :class:`TelegramApiError`."""
        if self._token is None:
            raise TelegramApiError("TELEGRAM_BOT_TOKEN is not configured")
        url = f"{API_BASE}/bot{self._token.get_secret_value()}/{method}"
        try:
            with httpx.Client(
                timeout=httpx.Timeout(HTTP_TIMEOUT_SEC, connect=HTTP_CONNECT_TIMEOUT_SEC),
                trust_env=False,
            ) as client:
                response = client.post(url, json=payload or {})
        except httpx.HTTPError as exc:  # в тексте исключения httpx может быть URL с токеном
            raise TelegramApiError(
                f"Telegram {method} request failed: {type(exc).__name__}"
            ) from None
        if response.status_code != 200:
            description = ""
            with contextlib.suppress(ValueError, AttributeError):
                description = str(response.json().get("description", ""))[:200]
            raise TelegramApiError(
                f"Telegram {method} answered HTTP {response.status_code} {description}".strip(),
                status=response.status_code,
            )
        try:
            body = response.json()
        except ValueError:
            raise TelegramApiError(f"Telegram {method} returned invalid JSON") from None
        if not isinstance(body, dict) or not body.get("ok"):
            raise TelegramApiError(f"Telegram {method} answered ok=false")
        return body.get("result")

    def bot_info(self) -> BotInfo | None:
        """Имя бота (``getMe``), кэш в процессе на 10 минут; ``None`` — не удалось узнать."""
        if self._token is None:
            return None
        self._retry_registration_in_background()
        now = self._clock()
        with self._lock:
            if self._info is not None and now < self._info[0]:
                return self._info[1]
        info: BotInfo | None = None
        try:
            result = self.call("getMe")
            username = result.get("username") if isinstance(result, dict) else None
            if isinstance(username, str) and username:
                name = result.get("first_name")
                info = BotInfo(username, name if isinstance(name, str) else None)
        except TelegramApiError:
            logger.warning("Telegram getMe failed")
        ttl = BOT_INFO_TTL_SEC if info else BOT_INFO_FAILURE_TTL_SEC
        with self._lock:
            self._info = (now + ttl, info)
        return info

    def get_updates(self, offset: int | None) -> list[dict[str, Any]]:
        """Новые обновления без ожидания (``timeout=0``), не больше 100 за раз."""
        payload: dict[str, Any] = {
            "timeout": 0,
            "limit": 100,
            "allowed_updates": ALLOWED_UPDATES,
        }
        if offset is not None:
            payload["offset"] = offset
        result = self.call("getUpdates", payload)
        if not isinstance(result, list):
            raise TelegramApiError("Telegram getUpdates returned an unexpected result")
        return [item for item in result if isinstance(item, dict)]

    def send_message(self, chat_id: str, text: str, *, html: bool = False) -> None:
        """``sendMessage``; ``html`` включает разметку HTML (экранирует вызывающий)."""
        try:
            self._reply_limiter.hit(chat_id)
        except RateLimitedError:
            raise TelegramApiError("reply skipped: too many replies to this chat") from None
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": True,
        }
        if html:
            payload["parse_mode"] = "HTML"
        self.call("sendMessage", payload)
