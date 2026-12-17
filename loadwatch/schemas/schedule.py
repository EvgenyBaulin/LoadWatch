"""Схемы API расписания."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Self

from pydantic import BaseModel, Field, model_validator


class ScheduleIn(BaseModel):
    """Расписание сайта: сценарий, cron и часовой пояс."""

    scenario_ids: list[uuid.UUID] | None = Field(default=None, min_length=1)
    scenario_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def accept_single_scenario(self) -> Self:
        """Старое поле сохраняется отдельно: сервис дополнит его хвостом списка."""
        if self.scenario_ids is None and (
            self.scenario_id is None or "scenario_ids" in self.model_fields_set
        ):
            raise ValueError("scenario_ids or scenario_id is required")
        return self

    cron: str = Field(min_length=9, max_length=100, examples=["0 */6 * * *"])
    timezone: str = Field(default="UTC", max_length=64, examples=["Europe/Moscow"])
    enabled: bool = True


class ScheduleOut(BaseModel):
    """Расписание в ответах API; все времена — в UTC."""

    scenario_ids: list[uuid.UUID]
    scenario_id: uuid.UUID | None
    cron: str
    timezone: str
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    upcoming: list[datetime] = Field(description="Ближайшие срабатывания (UTC)")
