"""Подключение чата Telegram по ссылке: коды, опрос обновлений бота, ответы в чат."""

from __future__ import annotations

import hashlib
import html
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy.orm import Session

from loadwatch.config import Settings
from loadwatch.db import utcnow
from loadwatch.errors import NotFoundError, TelegramNotConfiguredError, TelegramUnavailableError
from loadwatch.models import TelegramLink, User
from loadwatch.notifications.telegram_api import TelegramApiError, TelegramBotApi
from loadwatch.repositories.telegram_repository import TelegramRepository
from loadwatch.schemas.telegram import TelegramBotOut, TelegramLinkOut, TelegramLinkStatusOut

logger = logging.getLogger(__name__)

LINK_TTL = timedelta(minutes=10)
MAX_ACTIVE_LINKS = 5
KEEP_EXPIRED = timedelta(days=1)
CODE_BYTES = 24
TITLE_MAX = 100
# Один ключ на всё приложение: опрашивать getUpdates одновременно может только один запрос.
ADVISORY_LOCK_KEY = 0x4C57_5447  # "LWTG"
STALE_CURSOR = timedelta(days=6)  # после недели тишины Telegram выбирает update_id заново
MAX_REPLIES_PER_PULL = 20
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")
CHAT_TYPES = ("private", "group", "supergroup", "channel")
_CODE_CHARS = re.compile(r"[^A-Za-z0-9_-]")
_COMMAND_RE = re.compile(r"^/(start|id|help)(?:@(\w+))?(?:\s+(\S+))?\s*$", re.IGNORECASE)

REPLY_ID = {
    "ru": "ID этого чата: <code>{chat_id}</code>\n"
    "Вставьте его в LoadWatch: Уведомления → Добавить канал → Telegram.",
    "en": "ID of this chat: <code>{chat_id}</code>\n"
    "Paste it into LoadWatch: Notifications → Add channel → Telegram.",
}
REPLY_LINKED = {
    "ru": "Чат подключён к LoadWatch. Вернитесь на сайт и нажмите „Сохранить“.\n"
    "ID этого чата: <code>{chat_id}</code>",
    "en": "The chat is connected to LoadWatch. Go back to the site and press “Save”.\n"
    "ID of this chat: <code>{chat_id}</code>",
}


@dataclass(frozen=True, slots=True)
class Reply:
    """Ответ бота: отправляется после фиксации транзакции."""

    chat_id: str
    text: str


def hash_code(code: str) -> str:
    """SHA-256 кода: в базе хранится только он."""
    return hashlib.sha256(code.encode()).hexdigest()


def _new_code() -> str:
    """Код для параметра ``start`` (допустимы A–Z a–z 0–9 _ -), не короче 22 символов."""
    code = _CODE_CHARS.sub("", secrets.token_urlsafe(CODE_BYTES))
    return code if len(code) >= 22 else _new_code()


def _reply_language(sender: Any) -> str:
    """``ru`` для русского ``language_code`` отправителя, иначе ``en``."""
    code = sender.get("language_code") if isinstance(sender, dict) else None
    return "ru" if isinstance(code, str) and code.lower().split("-")[0] == "ru" else "en"


def _chat_title(chat: dict[str, Any]) -> str:
    """Название чата для списка каналов: имя собеседника или заголовок группы."""
    if chat.get("type") == "private":
        name = " ".join(
            str(part) for part in (chat.get("first_name"), chat.get("last_name")) if part
        )
        if not name and chat.get("username"):
            name = f"@{chat['username']}"
    else:
        name = str(chat.get("title") or "")
    return _CONTROL_CHARS.sub("", name).strip()[:TITLE_MAX]


class TelegramLinkService:
    """Коды подключения и разбор команд ``/start`` из обновлений бота."""

    def __init__(self, session: Session, settings: Settings, bot: TelegramBotApi) -> None:
        self._session = session
        self._settings = settings
        self._bot = bot
        self._repo = TelegramRepository(session)

    def bot_info(self) -> TelegramBotOut:
        """Настроен ли бот и как его зовут (``getMe``, кэш)."""
        if not self._bot.configured:
            return TelegramBotOut(configured=False)
        info = self._bot.bot_info()
        if info is None:
            return TelegramBotOut(configured=True)
        return TelegramBotOut(
            configured=True,
            username=info.username,
            name=info.name,
            link=f"https://t.me/{info.username}",
        )

    def create_link(self, owner: User) -> TelegramLinkOut:
        """Новый код на 10 минут; лишние действующие коды (больше пяти) гасятся."""
        if not self._bot.configured:
            raise TelegramNotConfiguredError()
        info = self._bot.bot_info()
        if info is None:  # токен есть, но getMe не ответил: сбой Telegram, а не настройки
            raise TelegramUnavailableError()
        now = utcnow()
        self._repo.delete_expired_before(owner.id, now - KEEP_EXPIRED)
        code = _new_code()
        link = self._repo.add_link(
            TelegramLink(user_id=owner.id, code_hash=hash_code(code), expires_at=now + LINK_TTL)
        )
        self._repo.expire_oldest_active(owner.id, now, keep=MAX_ACTIVE_LINKS)
        self._session.commit()
        return TelegramLinkOut(
            code=code,
            deep_link=f"https://t.me/{info.username}?start={code}",
            group_command=f"/start@{info.username} {code}",
            expires_at=link.expires_at,
        )

    def status(self, owner: User, code: str) -> TelegramLinkStatusOut:
        """Состояние кода; у ожидающего кода сначала забираются новые обновления бота."""
        code_hash = hash_code(code)
        link = self._repo.get_for_user(owner.id, code_hash)
        if link is None:
            raise NotFoundError()
        # В режиме вебхука обновления приходят сами (getUpdates дал бы 409): только чтение базы.
        if link.linked_at is None and link.expires_at > utcnow() and not self._bot.webhook_mode:
            self.pull_updates()
            self._session.expire_all()
            link = self._repo.get_for_user(owner.id, code_hash)
            if link is None:  # удалён параллельно
                raise NotFoundError()
        if link.linked_at is not None:
            chat_type = link.chat_type if link.chat_type in CHAT_TYPES else None
            return TelegramLinkStatusOut.model_validate(
                {
                    "status": "linked",
                    "chat_id": link.chat_id,
                    "chat_title": link.chat_title,
                    "chat_type": chat_type,
                }
            )
        expired = link.expires_at <= utcnow()
        self._session.rollback()  # завершает транзакцию чтения
        return TelegramLinkStatusOut(status="expired" if expired else "pending")

    def pull_updates(self) -> None:
        """Забирает обновления бота и привязывает чаты; сбой Telegram оставляет коды ждать."""
        bot_key = self._bot.bot_key
        if bot_key is None:
            return
        if not self._repo.try_advisory_lock(ADVISORY_LOCK_KEY):
            self._session.rollback()
            return  # опрос уже выполняет другой запрос
        stored = self._repo.cursor(bot_key)
        offset: int | None = None
        if stored is not None and utcnow() - stored[1] < STALE_CURSOR:
            offset = stored[0] + 1
        try:
            updates = self._bot.get_updates(offset)
        except TelegramApiError as exc:
            if exc.status == 409:
                logger.warning(
                    "Telegram getUpdates conflict: a webhook is set on this bot "
                    "(or another poller is running); polling is unavailable"
                )
            else:
                logger.warning("Telegram getUpdates failed: %s", exc)
            self._session.rollback()
            return
        replies: list[Reply] = []
        last_id: int | None = None
        for update in updates:
            update_id = update.get("update_id")
            if not isinstance(update_id, int):
                continue
            self._handle_isolated(update, replies)
            last_id = update_id if last_id is None else max(last_id, update_id)
        if last_id is not None:
            self._repo.save_cursor(bot_key, last_id)
        self._session.commit()  # снимает и блокировку: отправка идёт уже без неё
        self._send_replies(replies)

    def handle_webhook_update(self, update: dict[str, Any]) -> None:
        """Обновление из вебхука: по очереди; повтор того же ``update_id`` пропускается.

        Порядок обеспечивают ``max_connections=1`` и блокировка. «Меньше курсора» дублем не
        считается: после недели тишины Telegram выбирает ``update_id`` заново.
        """
        bot_key = self._bot.bot_key
        update_id = update.get("update_id")
        if bot_key is None or not isinstance(update_id, int):
            return
        self._repo.advisory_lock(ADVISORY_LOCK_KEY)
        stored = self._repo.cursor(bot_key)
        if stored is not None and update_id == stored[0]:
            self._session.rollback()
            return
        replies: list[Reply] = []
        self._handle_isolated(update, replies)
        self._repo.save_cursor(bot_key, update_id)
        self._session.commit()
        self._send_replies(replies)

    def _handle_isolated(self, update: dict[str, Any], replies: list[Reply]) -> None:
        """Обработка в savepoint: сбой откатывает только это обновление, курсор идёт дальше."""
        try:
            with self._session.begin_nested():
                self._handle(update, replies)
        except Exception as exc:  # одно кривое обновление не должно сорвать остальные
            logger.warning("Telegram update skipped: %s", type(exc).__name__)

    def _handle(self, update: dict[str, Any], replies: list[Reply]) -> None:
        """Команды ``/start [код]``, ``/id``, ``/help``; всё остальное игнорируется.

        Один обработчик для опроса и вебхука. Бот отвечает номером чата, а ``/start`` с
        действующим кодом ещё и подключает чат. Ответы только копятся в ``replies``.
        """
        message = update.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("text"), str):
            return
        chat = message.get("chat")
        if not isinstance(chat, dict) or "id" not in chat:
            return
        match = _COMMAND_RE.match(message["text"].strip())
        if match is None:
            return
        command, target, code = match.groups()
        if target is not None:
            info = self._bot.bot_info()
            # Имя бота неизвестно или чужое — команда не нам, молчим.
            if info is None or target.lower() != info.username.lower():
                return
        language = _reply_language(message.get("from"))
        chat_id = str(chat["id"])
        link = None
        if command.lower() == "start" and code is not None:
            link = self._repo.get_open_by_hash(hash_code(code), utcnow())
        if link is None:
            text = REPLY_ID[language].format(chat_id=html.escape(chat_id))
            site = self._bot.site_url
            if site:
                text += "\n" + html.escape(site)
            replies.append(Reply(chat_id, text))
            return
        link.chat_id = chat_id
        link.chat_title = _chat_title(chat) or None
        chat_type = chat.get("type")
        link.chat_type = chat_type if chat_type in CHAT_TYPES else None
        link.linked_at = utcnow()
        self._session.flush()
        replies.append(Reply(chat_id, REPLY_LINKED[language].format(chat_id=html.escape(chat_id))))

    def _send_replies(self, replies: list[Reply]) -> None:
        """Отправка ответов после коммита; сбой логируется и привязку не откатывает."""
        if len(replies) > MAX_REPLIES_PER_PULL:
            logger.warning(
                "Telegram replies capped: %d dropped", len(replies) - MAX_REPLIES_PER_PULL
            )
        for reply in replies[:MAX_REPLIES_PER_PULL]:
            try:
                self._bot.send_message(reply.chat_id, reply.text, html=True)
            except TelegramApiError as exc:
                logger.warning("Telegram sendMessage failed: %s", exc)
