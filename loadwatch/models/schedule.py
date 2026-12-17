"""Расписание регулярных тестов сайта."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from loadwatch.db import Base, TimestampMixin, UtcDateTime


class Schedule(TimestampMixin, Base):
    """Одно расписание на сайт: какие сценарии и когда запускать."""

    __tablename__ = "schedules"
    __table_args__ = (
        # Runner раз в минуту выбирает включённые расписания, которым пора.
        Index("ix_schedules_enabled_next_run_at", "enabled", "next_run_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    site_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("sites.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    # Колонка совместимости со старой версией; будет удалена в следующем релизе.
    _legacy_scenario_id: Mapped[uuid.UUID | None] = mapped_column(
        "scenario_id", Uuid, ForeignKey("scenarios.id", ondelete="SET NULL"), index=True
    )
    scenarios: Mapped[list[ScheduleScenario]] = relationship(
        cascade="all, delete-orphan", order_by="ScheduleScenario.position", lazy="selectin"
    )

    @property
    def scenario_ids(self) -> list[uuid.UUID]:
        """Идентификаторы сценариев в порядке запуска."""
        return [item.scenario_id for item in self.scenarios]

    @scenario_ids.setter
    def scenario_ids(self, values: list[uuid.UUID]) -> None:
        self.scenarios = [
            ScheduleScenario(scenario_id=value, position=index)
            for index, value in enumerate(values)
        ]
        self._legacy_scenario_id = values[0] if values else None

    @property
    def scenario_id(self) -> uuid.UUID | None:
        """Первый сценарий для совместимости со старым API."""
        return self._legacy_scenario_id

    @scenario_id.setter
    def scenario_id(self, value: uuid.UUID | None) -> None:
        self.scenario_ids = [value] if value else []

    cron: Mapped[str] = mapped_column(String(100), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    next_run_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    last_run_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    def __repr__(self) -> str:
        return f"Schedule(site_id={self.site_id!s}, cron={self.cron!r}, tz={self.timezone!r})"


class ScheduleScenario(Base):
    """Сценарий в расписании с явным порядком запуска."""

    __tablename__ = "schedule_scenarios"

    schedule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("schedules.id", ondelete="CASCADE"), primary_key=True
    )
    scenario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("scenarios.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
