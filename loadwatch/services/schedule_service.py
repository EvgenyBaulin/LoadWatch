"""Расписания: когда запускать тесты (cron в часовом поясе расписания)."""

from __future__ import annotations

import itertools
import logging
import re
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import CroniterBadDateError, croniter
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from loadwatch.config import Settings
from loadwatch.db import utcnow
from loadwatch.errors import InvalidScheduleError, NotFoundError, ScheduleBatchTooLongError
from loadwatch.flow import parse_flow
from loadwatch.models import RunSource, Scenario, Schedule, Site, TestRun, User
from loadwatch.repositories.run_repository import RunRepository
from loadwatch.repositories.scenario_repository import ScenarioRepository
from loadwatch.repositories.schedule_repository import ScheduleRepository
from loadwatch.repositories.site_repository import SiteRepository
from loadwatch.runner.profiles import ProfileLimits, profile_from_dict
from loadwatch.schemas.schedule import ScheduleIn, ScheduleOut

logger = logging.getLogger(__name__)

PREVIEW_RUNS = 3


def preset_interval_sec(cron: str) -> int | None:
    """Интервал готового варианта; произвольный cron проверяется без оценки пакета."""
    normalized = " ".join(cron.split())
    if normalized in {"*/30 * * * *", "0,30 * * * *"}:
        return 1800
    if normalized == "0 * * * *":
        return 3600
    if re.fullmatch(r"\d{1,2} \d{1,2} \* \* (\*|1-5|[0-6])", normalized):
        return 7 * 86400 if normalized.split()[-1] in "0123456" else 86400
    return None


def next_runs(cron: str, timezone: str, after: datetime, count: int = 1) -> list[datetime]:
    """Ближайшие ``count`` срабатываний строго после ``after``, в UTC.

    Cron считается в часовом поясе расписания: «0 9 * * *» в Europe/Moscow — это
    09:00 по Москве, то есть 06:00 UTC, и при переходе на летнее время в других
    поясах час срабатывания в UTC сдвигается вместе с ним.
    """
    zone = ZoneInfo(timezone)
    iterator = croniter(cron, after.astimezone(zone))
    return [iterator.get_next(datetime).astimezone(ZoneInfo("UTC")) for _ in range(count)]


def validate_schedule(cron: str, timezone: str, min_interval_sec: int) -> None:
    """Проверяет выражение, пояс и что тесты не чаще ``min_interval_sec``."""
    if not croniter.is_valid(cron) or len(cron.split()) != 5:
        raise InvalidScheduleError("cron must have 5 fields, e.g. '0 */6 * * *'")
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidScheduleError("unknown time zone") from exc
    # Минимальный интервал по ближайшему дню срабатываний: «*/1 * * * *» не пройдёт.
    try:
        runs = next_runs(cron, timezone, utcnow(), count=50)
    except CroniterBadDateError as exc:  # например, 31 февраля
        raise InvalidScheduleError("this cron expression never fires") from exc
    gaps = [(b - a).total_seconds() for a, b in itertools.pairwise(runs)]
    if gaps and min(gaps) < min_interval_sec:
        raise InvalidScheduleError(
            f"tests cannot run more often than every {min_interval_sec // 60} minutes"
        )


class ScheduleService:
    """Расписания сайтов владельца и создание запусков по ним (для runner)."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._schedules = ScheduleRepository(session)
        self._sites = SiteRepository(session)
        self._scenarios = ScenarioRepository(session)
        self._runs = RunRepository(session)

    def get(self, owner: User, site_id: uuid.UUID) -> ScheduleOut | None:
        """Расписание сайта или ``None``."""
        site = self._site(owner, site_id)
        schedule = self._schedules.get_for_site(site.id)
        return self._out(schedule) if schedule is not None else None

    def put(self, owner: User, site_id: uuid.UUID, data: ScheduleIn) -> ScheduleOut:
        """Создаёт или заменяет расписание сайта."""
        site = self._site(owner, site_id)
        # Общий порядок блокировок: сайт, расписание, затем проверки сценариев.
        if self._sites.lock(site.id) is None:
            raise NotFoundError()
        schedule = self._schedules.get_for_site(site.id, for_update=True)
        scenario_ids = data.scenario_ids
        if scenario_ids is None:
            if data.scenario_id is None:
                raise InvalidScheduleError("scenario_ids or scenario_id is required")
            scenario_ids = [data.scenario_id] + (schedule.scenario_ids[1:] if schedule else [])
        if len(scenario_ids) > self._settings.max_schedule_scenarios:
            raise InvalidScheduleError(
                f"select at most {self._settings.max_schedule_scenarios} scenarios"
            )
        if len(set(scenario_ids)) != len(scenario_ids):
            raise InvalidScheduleError("scenario_ids must be unique")
        scenarios: list[Scenario] = []
        for scenario_id in scenario_ids:
            scenario = self._scenarios.get_owned(scenario_id, owner.id)
            if scenario is None or scenario.site_id != site.id:
                raise NotFoundError("Scenario not found")
            scenarios.append(scenario)
        validate_schedule(data.cron, data.timezone, self._settings.site_cooldown_sec)
        self._validate_batch(data.cron, scenarios)
        schedule = schedule or self._schedules.add(Schedule(site_id=site.id, cron=data.cron))
        schedule.scenario_ids = scenario_ids
        schedule.cron = data.cron
        schedule.timezone = data.timezone
        schedule.enabled = data.enabled
        schedule.next_run_at = (
            next_runs(data.cron, data.timezone, utcnow())[0] if data.enabled else None
        )
        self._session.commit()
        return self._out(schedule)

    def enqueue_due(self, *, now: datetime | None = None, limit: int = 50) -> list[TestRun]:
        """Создаёт запуски для расписаний, которым пора (вызывает runner).

        Пропущенные срабатывания (runner не работал) не накапливаются: создаётся
        одна последовательность, а следующее время считается от «сейчас».
        """
        now = now or utcnow()
        created: list[TestRun] = []
        for schedule in self._schedules.due_for_update(now, limit=limit):
            site_id = schedule.site_id
            try:
                # Ошибка одного пакета откатывает только его, остальные сайты продолжают работу.
                with self._session.begin_nested():
                    batch = self._make_runs(schedule, now)
                created.extend(batch)
            except IntegrityError:
                logger.exception("Schedule of site %s skipped: batch integrity error", site_id)
        self._session.commit()
        return created

    def _make_runs(self, schedule: Schedule, now: datetime) -> list[TestRun]:
        """Ставит весь пакет в очередь; паузы между тестами соблюдает runner."""
        site = self._sites.lock(schedule.site_id)
        current = self._schedules.get_for_site(schedule.site_id, for_update=True)
        if (
            current is None
            or not current.enabled
            or current.next_run_at is None
            or current.next_run_at > now
        ):
            return []
        schedule = current
        schedule.next_run_at = next_runs(schedule.cron, schedule.timezone, now)[0]
        if site is None or not site.is_verified or not schedule.scenario_ids:
            logger.info(
                "Schedule of site %s skipped: site or scenarios unavailable", schedule.site_id
            )
            return []
        if self._runs.has_active(site.id, scheduled_only=True):
            logger.info("Schedule of site %s skipped: unfinished batch", site.id)
            return []
        runs: list[TestRun] = []
        for position, scenario_id in enumerate(schedule.scenario_ids):
            scenario = self._scenarios.get(scenario_id)
            if scenario is None:
                logger.info("Schedule scenario %s skipped: scenario unavailable", scenario_id)
                continue
            secret_names = {row.name for row in self._scenarios.secrets(scenario.id)}
            if parse_flow(scenario.flow).secret_names() - secret_names:
                logger.info("Schedule scenario %s skipped: missing secrets", scenario_id)
                continue
            runs.append(
                self._runs.add(
                    TestRun(
                        site_id=site.id,
                        scenario_id=scenario_id,
                        source=RunSource.SCHEDULE.value,
                        queued_at=now,
                        schedule_position=position,
                    )
                )
            )
        if runs:
            schedule.last_run_at = now
        return runs

    def _validate_batch(self, cron: str, scenarios: list[Scenario]) -> None:
        """Проверяет запас времени по самому длинному сценарию с учётом лимитов."""
        interval = preset_interval_sec(cron)
        if interval is None:
            return
        limits = ProfileLimits(
            max_rate=self._settings.max_rps,
            max_duration_sec=self._settings.max_duration_sec,
        )
        durations: list[float] = []
        for scenario in scenarios:
            try:
                duration = profile_from_dict(scenario.load_profile).clamp(limits).duration_sec
            except (TypeError, ValueError):
                duration = self._settings.max_duration_sec
            durations.append(duration)
        required = len(scenarios) * (max(durations) + self._settings.site_cooldown_sec)
        if required > interval:
            raise ScheduleBatchTooLongError(
                f"Scheduled batch needs {required:g} seconds including cooldowns, "
                f"but the schedule interval is {interval} seconds; "
                "select fewer scenarios or a longer interval"
            )

    def _out(self, schedule: Schedule) -> ScheduleOut:
        preview = (
            next_runs(schedule.cron, schedule.timezone, utcnow(), PREVIEW_RUNS)
            if schedule.enabled
            else []
        )
        return ScheduleOut(
            scenario_ids=schedule.scenario_ids,
            scenario_id=schedule.scenario_id,
            cron=schedule.cron,
            timezone=schedule.timezone,
            enabled=schedule.enabled,
            next_run_at=schedule.next_run_at,
            last_run_at=schedule.last_run_at,
            upcoming=preview,
        )

    def _site(self, owner: User, site_id: uuid.UUID) -> Site:
        site = self._sites.get_owned(site_id, owner.id)
        if site is None:
            raise NotFoundError()
        return site
