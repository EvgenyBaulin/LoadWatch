"""Схемы API подключения Telegram по ссылке."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class TelegramBotOut(BaseModel):
    """Бот сервера: настроен ли он и под каким именем его искать."""

    configured: bool
    username: str | None = None
    name: str | None = None
    link: str | None = None


class TelegramLinkOut(BaseModel):
    """Новый код подключения (показывается при создании)."""

    code: str
    deep_link: str
    group_command: str
    expires_at: datetime


class TelegramLinkStatusOut(BaseModel):
    """Состояние кода: ждёт нажатия Start, чат подключён или код устарел."""

    status: Literal["pending", "linked", "expired"]
    chat_id: str | None = None
    chat_title: str | None = None
    chat_type: Literal["private", "group", "supergroup", "channel"] | None = None


class TelegramLinkStatusIn(BaseModel):
    """Код, состояние которого нужно узнать (в теле, а не в адресе: адреса попадают в логи)."""

    code: str = Field(min_length=1, max_length=128)
