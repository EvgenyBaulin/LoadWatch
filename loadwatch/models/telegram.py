"""Подключение чатов Telegram по ссылке: одноразовые коды и курсор опроса бота."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from loadwatch.db import Base, UtcDateTime, utcnow


class TelegramLink(Base):
    """Код подключения чата: сам код не хранится, только его SHA-256."""

    __tablename__ = "telegram_links"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    code_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    chat_id: Mapped[str | None] = mapped_column(Text)
    chat_title: Mapped[str | None] = mapped_column(Text)
    chat_type: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime, nullable=False)
    linked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    def __repr__(self) -> str:
        return f"TelegramLink(id={self.id!s}, user_id={self.user_id!s})"


class TelegramUpdateCursor(Base):
    """Последний обработанный ``update_id`` бота (ключ — хеш id бота, а не токен)."""

    __tablename__ = "telegram_update_cursors"

    bot_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_update_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )
