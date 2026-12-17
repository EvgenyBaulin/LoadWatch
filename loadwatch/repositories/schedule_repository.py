"""Работа с таблицей ``schedules``."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from loadwatch.models import Schedule, Site


class ScheduleRepository:
    """Доступ к расписаниям; транзакцией управляет сервис."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_for_site(self, site_id: uuid.UUID, *, for_update: bool = False) -> Schedule | None:
        """Расписание сайта."""
        query = select(Schedule).where(Schedule.site_id == site_id)
        if for_update:
            query = query.with_for_update().execution_options(populate_existing=True)
        return self._session.scalar(query)

    def add(self, schedule: Schedule) -> Schedule:
        """Добавляет расписание."""
        self._session.add(schedule)
        self._session.flush()
        return schedule

    def remove_scenario(self, site_id: uuid.UUID, scenario_id: uuid.UUID) -> None:
        """Удаляет сценарий из расписания; пустое расписание выключает."""
        schedule = self.get_for_site(site_id, for_update=True)
        if schedule is None:
            return
        schedule.scenario_ids = [value for value in schedule.scenario_ids if value != scenario_id]
        if not schedule.scenarios:
            schedule.enabled = False
            schedule.next_run_at = None

    def due_for_update(self, now: datetime, *, limit: int) -> Sequence[Schedule]:
        """Включённые расписания, которым пора; сначала блокируются сайты.

        ``SKIP LOCKED`` разделяет сайты между runner. Строку расписания сервис
        блокирует и перечитывает после сайта, как при сохранении и удалении сценария.
        """
        return self._session.scalars(
            select(Schedule)
            .join(Site, Site.id == Schedule.site_id)
            .where(Schedule.enabled.is_(True), Schedule.next_run_at <= now)
            .order_by(Schedule.next_run_at)
            .limit(limit)
            .with_for_update(of=Site, skip_locked=True)
        ).all()
