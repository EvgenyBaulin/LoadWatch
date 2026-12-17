"""Расписания: часовые пояса, проверка cron, создание запусков по расписанию."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from loadwatch.config import Settings
from loadwatch.db import utcnow
from loadwatch.errors import InvalidScheduleError, ScheduleBatchTooLongError
from loadwatch.models import RunStatus, Scenario, Schedule, Site, TestRun, User
from loadwatch.repositories.run_repository import RunRepository
from loadwatch.services.schedule_service import (
    ScheduleService,
    next_runs,
    preset_interval_sec,
    validate_schedule,
)


def utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def test_cron_in_moscow_time() -> None:
    [run] = next_runs("0 9 * * *", "Europe/Moscow", utc(2026, 1, 10, 12, 0))
    assert run == utc(2026, 1, 11, 6, 0)  # 09:00 МСК = 06:00 UTC
    assert run.tzinfo is not None and run.utcoffset() == timedelta(0)


def test_cron_follows_daylight_saving_time() -> None:
    """В Амстердаме 09:00 зимой — 08:00 UTC, летом — 07:00 UTC."""
    winter, summer = (
        next_runs("0 9 * * *", "Europe/Amsterdam", utc(2026, 3, 27, 12))[0],
        next_runs("0 9 * * *", "Europe/Amsterdam", utc(2026, 3, 29, 12))[0],
    )
    assert winter == utc(2026, 3, 28, 8)
    assert summer == utc(2026, 3, 30, 7)


def test_cron_in_utc_and_several_runs() -> None:
    runs = next_runs("0 */6 * * *", "UTC", utc(2026, 1, 1, 0, 0), count=3)
    assert runs == [utc(2026, 1, 1, 6), utc(2026, 1, 1, 12), utc(2026, 1, 1, 18)]


@pytest.mark.parametrize(
    ("cron", "timezone", "message"),
    [
        ("not a cron", "UTC", "5 fields"),
        ("0 9 * * * *", "UTC", "5 fields"),
        ("0 9 * * *", "Mars/Base", "time zone"),
        ("* * * * *", "UTC", "more often"),
        ("*/2 * * * *", "UTC", "more often"),
        ("0 0 31 2 *", "UTC", "never fires"),
    ],
)
def test_invalid_schedules(cron: str, timezone: str, message: str) -> None:
    with pytest.raises(InvalidScheduleError, match=message):
        validate_schedule(cron, timezone, min_interval_sec=300)


def test_valid_schedule() -> None:
    validate_schedule("*/5 * * * *", "UTC", min_interval_sec=300)
    validate_schedule("30 3 * * 1", "Asia/Tokyo", min_interval_sec=300)


@pytest.mark.parametrize(
    ("cron", "interval"),
    [
        ("0 * * * *", 3600),
        ("*/30 * * * *", 1800),
        ("0,30 * * * *", 1800),
        ("17 3 * * *", 86400),
        ("17 3 * * 1-5", 86400),
        ("17 3 * * 0", 604800),
        ("17 3 * * 6", 604800),
        ("*/15 * * * *", None),
        ("0 */6 * * *", None),
    ],
)
def test_preset_intervals(cron: str, interval: int | None) -> None:
    assert preset_interval_sec(cron) == interval


@pytest.mark.parametrize("cooldown", [299, 300, 301])
@pytest.mark.parametrize(
    "profile",
    [
        {"type": "constant", "rate": 1, "duration_sec": 600},
        {"type": "constant", "rate": 1, "duration_sec": 1200},
        {"type": "ramp_up", "start_rate": 1, "end_rate": 2, "ramp_sec": 200, "hold_sec": 400},
        {"type": "step", "start_rate": 1, "step_rate": 1, "step_duration_sec": 100, "max_steps": 6},
        {},
    ],
)
def test_batch_duration_boundary_and_fallback(
    make_settings: Callable[..., Settings], profile: dict[str, Any], cooldown: int
) -> None:
    """Считается максимум длительностей, включая все ступени, лимиты и запасной вариант."""
    scenarios = [
        Scenario(load_profile=profile),
        Scenario(load_profile={"type": "constant", "rate": 1, "duration_sec": 1}),
    ]
    with Session() as session:
        service = ScheduleService(
            session, make_settings(max_duration_sec=600, site_cooldown_sec=cooldown)
        )
        if cooldown <= 300:
            service._validate_batch("*/30 * * * *", scenarios)
        else:
            with pytest.raises(ScheduleBatchTooLongError, match="1802 seconds"):
                service._validate_batch("*/30 * * * *", scenarios)
        # Произвольный cron не проверяется на вместимость пакета.
        service._validate_batch("*/15 * * * *", scenarios)


@pytest.fixture
def session(clean_database: str) -> Iterator[Session]:
    engine = create_engine(clean_database)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


def make_schedule(
    session: Session,
    *,
    next_run_at: datetime,
    verified: bool = True,
    enabled: bool = True,
    host: str = "example.com",
) -> Schedule:
    user = User(email=f"{host}@example.com", password_hash="x")
    session.add(user)
    session.flush()
    site = Site(
        owner_id=user.id,
        name=host,
        url=f"https://{host}",
        verification_status="verified" if verified else "pending",
    )
    session.add(site)
    session.flush()
    scenario = Scenario(
        site_id=site.id, name="s", load_profile={"type": "constant", "rate": 1, "duration_sec": 1}
    )
    session.add(scenario)
    session.flush()
    schedule = Schedule(
        site_id=site.id,
        scenario_id=scenario.id,
        cron="0 * * * *",
        timezone="UTC",
        enabled=enabled,
        next_run_at=next_run_at,
    )
    session.add(schedule)
    session.commit()
    return schedule


@pytest.fixture
def service(session: Session, make_settings: Callable[..., Settings]) -> ScheduleService:
    return ScheduleService(session, make_settings(site_cooldown_sec=300))


def test_due_schedule_creates_one_run_and_skips_missed(
    session: Session, service: ScheduleService
) -> None:
    now = utc(2026, 5, 1, 10, 30)
    # runner не работал три часа: срабатывания 08:00, 09:00, 10:00 пропущены
    schedule = make_schedule(session, next_run_at=utc(2026, 5, 1, 8, 0))
    [run] = service.enqueue_due(now=now)
    assert (run.status, run.source) == (RunStatus.QUEUED, "schedule")
    session.refresh(schedule)
    assert schedule.next_run_at == utc(2026, 5, 1, 11, 0)
    assert schedule.last_run_at == now
    assert service.enqueue_due(now=now) == []


def test_not_due_and_disabled_schedules(session: Session, service: ScheduleService) -> None:
    make_schedule(session, next_run_at=utcnow() + timedelta(hours=1))
    make_schedule(
        session, next_run_at=utcnow() - timedelta(minutes=1), enabled=False, host="b.example"
    )
    assert service.enqueue_due() == []


def test_unverified_site_is_skipped_but_schedule_advances(
    session: Session, service: ScheduleService
) -> None:
    schedule = make_schedule(session, next_run_at=utcnow() - timedelta(minutes=1), verified=False)
    assert service.enqueue_due() == []
    session.refresh(schedule)
    assert schedule.next_run_at is not None and schedule.next_run_at > utcnow()


def test_scheduled_runs_queue_during_cooldown_and_wait_for_claim(
    session: Session, service: ScheduleService
) -> None:
    schedule = make_schedule(session, next_run_at=utcnow() - timedelta(minutes=1))
    session.add(TestRun(site_id=schedule.site_id, scenario_id=schedule.scenario_id))
    session.commit()
    assert len(service.enqueue_due()) == 1  # расписание ждёт ручной запуск в очереди

    other = make_schedule(session, next_run_at=utcnow() - timedelta(minutes=1), host="c.example")
    session.add(
        TestRun(
            site_id=other.site_id,
            scenario_id=other.scenario_id,
            status="finished",
            started_at=utcnow() - timedelta(seconds=90),
            finished_at=utcnow() - timedelta(seconds=60),
        )
    )
    session.commit()
    [waiting] = service.enqueue_due()
    repo = RunRepository(session)
    # Первый сайт занят ручным запуском; второй ждёт окончания паузы.
    manual = repo.claim_next(max_running=3, now=utcnow(), site_cooldown_sec=300)
    assert manual is not None and manual.site_id == schedule.site_id
    session.commit()
    assert repo.claim_next(max_running=3, now=utcnow(), site_cooldown_sec=300) is None
    ready = repo.claim_next(
        max_running=3, now=utcnow() + timedelta(seconds=300), site_cooldown_sec=300
    )
    assert ready is not None and ready.id == waiting.id


def test_deleted_scenario_is_skipped(session: Session, service: ScheduleService) -> None:
    schedule = make_schedule(session, next_run_at=utcnow() - timedelta(minutes=1))
    schedule.scenario_id = None
    session.commit()
    assert service.enqueue_due() == []


def test_two_runners_do_not_double_schedule(
    session: Session, make_settings: Callable[..., Settings], clean_database: str
) -> None:
    """Пока первый runner держит сайт, второй пропускает его расписание (SKIP LOCKED)."""
    from loadwatch.repositories.schedule_repository import ScheduleRepository

    make_schedule(session, next_run_at=utcnow() - timedelta(minutes=1))
    engine = create_engine(clean_database)
    with Session(engine) as first, Session(engine) as second:
        locked = ScheduleRepository(first).due_for_update(utcnow(), limit=10)
        assert len(locked) == 1
        assert ScheduleRepository(second).due_for_update(utcnow(), limit=10) == []
        first.rollback()
    engine.dispose()


def test_batch_is_ordered_serial_and_not_duplicated(
    session: Session, service: ScheduleService, caplog: pytest.LogCaptureFixture
) -> None:
    """Три запуска идут по очереди, следующий тик не повторяет незавершённый пакет."""
    import logging

    now = utcnow()
    schedule = make_schedule(session, next_run_at=now - timedelta(minutes=1))
    scenarios = [
        Scenario(site_id=schedule.site_id, name=f"s{i}", load_profile={}) for i in range(2)
    ]
    session.add_all(scenarios)
    session.flush()
    ids = [scenarios[1].id, schedule.scenario_id, scenarios[0].id]
    assert all(ids)
    schedule.scenario_ids = [value for value in ids if value is not None]
    session.commit()
    runs = service.enqueue_due(now=now)
    assert [run.scenario_id for run in runs] == ids
    repo = RunRepository(session)
    for index, expected in enumerate(runs):
        claimed = repo.claim_next(max_running=3, now=now, site_cooldown_sec=300)
        assert claimed is not None and claimed.id == expected.id
        session.commit()
        assert repo.claim_next(max_running=3, now=now, site_cooldown_sec=300) is None
        if index == 0:
            with caplog.at_level(logging.INFO):
                assert service.enqueue_due(now=now + timedelta(hours=2)) == []
            assert "unfinished batch" in caplog.text
        claimed.status = "finished"
        claimed.started_at = now - timedelta(seconds=1)
        claimed.finished_at = now
        session.commit()
        assert (
            repo.claim_next(max_running=3, now=now + timedelta(seconds=299), site_cooldown_sec=300)
            is None
        )
        now += timedelta(seconds=300)
    assert len(service.enqueue_due(now=now + timedelta(hours=4))) == 3


def test_enqueue_refreshes_schedule_after_scenario_deletion(
    session: Session, service: ScheduleService, make_settings: Callable[..., Settings]
) -> None:
    """Список, прочитанный до удаления в другой транзакции, не используется для пакета."""
    from loadwatch.services.scenario_service import ScenarioService

    now = utcnow()
    schedule = make_schedule(session, next_run_at=now - timedelta(minutes=1))
    first = schedule.scenario_id
    assert first is not None
    remaining = Scenario(site_id=schedule.site_id, name="remaining", load_profile={})
    session.add(remaining)
    session.flush()
    schedule.scenario_ids = [first, remaining.id]
    session.commit()
    site = session.get(Site, schedule.site_id)
    assert site is not None
    with Session(session.get_bind()) as other:
        owner = other.get(User, site.owner_id)
        assert owner is not None
        ScenarioService(other, make_settings()).delete(owner, first)
    assert schedule.scenario_ids == [first, remaining.id]
    [run] = service.enqueue_due(now=now)
    assert run.scenario_id == remaining.id
    assert schedule.scenario_id == remaining.id


def test_batch_integrity_failure_rolls_back_only_one_site(
    session: Session,
    service: ScheduleService,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Ошибка второго INSERT отменяет первый INSERT, но не пакет следующего сайта."""
    import uuid

    from sqlalchemy import func, select

    now = utcnow()
    broken = make_schedule(session, next_run_at=now - timedelta(minutes=2))
    extra = Scenario(site_id=broken.site_id, name="extra", load_profile={})
    session.add(extra)
    session.flush()
    broken.scenario_ids = [*broken.scenario_ids, extra.id]
    session.commit()
    good = make_schedule(session, next_run_at=now - timedelta(minutes=1), host="good.example")
    original_add = RunRepository.add

    def fail_second(repo: RunRepository, run: TestRun) -> TestRun:
        if run.scenario_id == extra.id:
            run.scenario_id = uuid.uuid4()
        return original_add(repo, run)

    monkeypatch.setattr(RunRepository, "add", fail_second)
    [run] = service.enqueue_due(now=now)
    assert run.site_id == good.site_id
    assert (
        session.scalar(
            select(func.count()).select_from(TestRun).where(TestRun.site_id == broken.site_id)
        )
        == 0
    )
    assert "batch integrity error" in caplog.text


def test_schedule_skips_missing_secrets_and_keeps_other_scenarios(
    session: Session, service: ScheduleService, caplog: pytest.LogCaptureFixture
) -> None:
    """Сохранение разрешено, сценарий без секрета пропускается без отмены остальных."""
    import logging

    from loadwatch.schemas.schedule import ScheduleIn

    schedule = make_schedule(session, next_run_at=utcnow() - timedelta(minutes=1))
    missing = Scenario(
        site_id=schedule.site_id,
        name="missing",
        load_profile={"type": "constant", "rate": 1, "duration_sec": 1},
        flow=[{"name": "home", "path": "/", "headers": {"X-Key": "{{secret.KEY}}"}}],
    )
    last = Scenario(site_id=schedule.site_id, name="last", load_profile={})
    session.add_all([missing, last])
    session.flush()
    ids = [*schedule.scenario_ids, missing.id, last.id]
    site = session.get(Site, schedule.site_id)
    assert site is not None
    owner = session.get(User, site.owner_id)
    assert owner is not None
    saved = service.put(owner, site.id, ScheduleIn(scenario_ids=ids, cron="0 * * * *"))
    assert saved.scenario_ids == ids
    schedule.next_run_at = utcnow() - timedelta(minutes=1)
    session.commit()
    with caplog.at_level(logging.INFO):
        runs = service.enqueue_due()
    assert [run.scenario_id for run in runs] == [ids[0], ids[2]]
    assert [run.schedule_position for run in runs] == [0, 2]
    assert f"Schedule scenario {missing.id} skipped: missing secrets" in caplog.text
