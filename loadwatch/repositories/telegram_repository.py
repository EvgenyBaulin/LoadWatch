"""Работа с таблицами ``telegram_links`` и ``telegram_update_cursors``."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from loadwatch.db import utcnow
from loadwatch.models import TelegramLink, TelegramUpdateCursor


class TelegramRepository:
    """Доступ к кодам подключения и курсору; транзакцией управляет сервис."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add_link(self, link: TelegramLink) -> TelegramLink:
        """Добавляет код."""
        self._session.add(link)
        self._session.flush()
        return link

    def get_for_user(self, user_id: uuid.UUID, code_hash: str) -> TelegramLink | None:
        """Код пользователя; чужой код не находится."""
        return self._session.scalar(
            select(TelegramLink).where(
                TelegramLink.user_id == user_id, TelegramLink.code_hash == code_hash
            )
        )

    def get_open_by_hash(self, code_hash: str, now: datetime) -> TelegramLink | None:
        """Действующий код, к которому ещё не подключён чат; строка блокируется."""
        return self._session.scalar(
            select(TelegramLink)
            .where(
                TelegramLink.code_hash == code_hash,
                TelegramLink.linked_at.is_(None),
                TelegramLink.expires_at > now,
            )
            .with_for_update()
        )

    def expire_oldest_active(self, user_id: uuid.UUID, now: datetime, *, keep: int) -> None:
        """Оставляет у пользователя не больше ``keep`` действующих кодов, старые гасит."""
        active = self._session.scalars(
            select(TelegramLink.id)
            .where(
                TelegramLink.user_id == user_id,
                TelegramLink.linked_at.is_(None),
                TelegramLink.expires_at > now,
            )
            .order_by(TelegramLink.created_at.desc(), TelegramLink.id)
        ).all()
        stale = active[keep:]
        if stale:
            self._session.execute(
                update(TelegramLink).where(TelegramLink.id.in_(stale)).values(expires_at=now)
            )

    def delete_expired_before(self, user_id: uuid.UUID, cutoff: datetime) -> None:
        """Удаляет коды пользователя, истёкшие раньше ``cutoff``."""
        self._session.execute(
            delete(TelegramLink).where(
                TelegramLink.user_id == user_id, TelegramLink.expires_at < cutoff
            )
        )

    def try_advisory_lock(self, key: int) -> bool:
        """Блокировка до конца транзакции; ``False`` — её держит другой запрос."""
        return bool(self._session.scalar(select(func.pg_try_advisory_xact_lock(key))))

    def advisory_lock(self, key: int) -> None:
        """Ждёт блокировку до конца транзакции (вебхук обрабатывает обновления по очереди)."""
        self._session.execute(select(func.pg_advisory_xact_lock(key)))

    def cursor(self, bot_key: str) -> tuple[int, datetime] | None:
        """Последний обработанный ``update_id`` и время его сохранения."""
        row = self._session.get(TelegramUpdateCursor, bot_key)
        return None if row is None else (row.last_update_id, row.updated_at)

    def save_cursor(self, bot_key: str, last_update_id: int) -> None:
        """Сохраняет курсор (создаёт строку при первом опросе)."""
        row = self._session.get(TelegramUpdateCursor, bot_key)
        if row is None:
            self._session.add(
                TelegramUpdateCursor(
                    bot_key=bot_key, last_update_id=last_update_id, updated_at=utcnow()
                )
            )
        else:
            row.last_update_id = last_update_id
            row.updated_at = utcnow()
        self._session.flush()
