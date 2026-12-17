"""Миграции: совпадение с ORM-моделями и перевод подтверждения на DNS."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import loadwatch.models  # noqa: F401
from loadwatch.db import Base
from loadwatch.models import Site, User
from tests.conftest import alembic_config


def test_models_and_migrations_are_in_sync(migrated_database: str) -> None:
    engine = create_engine(migrated_database)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        diff = compare_metadata(context, Base.metadata)
    engine.dispose()
    assert diff == [], f"run `alembic revision --autogenerate`: {diff}"


def test_dns_only_migration_converts_file_method(migrated_database: str) -> None:
    config = alembic_config(migrated_database)
    engine = create_engine(migrated_database)
    command.downgrade(config, "0008")
    try:
        # Схема 0008 совпадает с моделями во всём, кроме CHECK на способ проверки.
        with Session(engine) as session:
            user = User(email="m@example.com", password_hash="x")
            session.add(user)
            session.flush()
            session.add(
                Site(
                    owner_id=user.id,
                    name="old",
                    url="https://old.example.com",
                    verification_status="verified",
                    verification_method="http",
                )
            )
            session.commit()
        command.upgrade(config, "head")

        with engine.connect() as connection:
            row = connection.execute(
                text("SELECT verification_method, verification_status FROM sites")
            ).one()
        assert tuple(row) == ("dns", "verified")

        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(text("UPDATE sites SET verification_method = 'http'"))

        command.downgrade(config, "0008")
        with engine.begin() as connection:
            connection.execute(text("UPDATE sites SET verification_method = 'http'"))
    finally:
        command.upgrade(config, "head")
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM users"))
        engine.dispose()


def test_every_revision_loads_without_migration_context(migrated_database: str) -> None:
    script = ScriptDirectory.from_config(alembic_config(migrated_database))

    revisions = list(script.walk_revisions())

    assert revisions
    assert script.get_heads() == ["0011"]


def test_telegram_links_migration_up_and_down(migrated_database: str) -> None:
    config = alembic_config(migrated_database)
    engine = create_engine(migrated_database)
    tables = {"telegram_links", "telegram_update_cursors"}
    try:
        command.downgrade(config, "0009")
        assert not tables & set(inspect(engine).get_table_names())
        command.upgrade(config, "head")
        names = set(inspect(engine).get_table_names())
        assert tables <= names
        columns = {c["name"] for c in inspect(engine).get_columns("telegram_links")}
        assert {"code_hash", "chat_id", "chat_title", "chat_type", "linked_at"} <= columns
    finally:
        command.upgrade(config, "head")
        engine.dispose()


def test_schedule_sequence_migration_preserves_data(migrated_database: str) -> None:
    """Старый сценарий переносится, откат оставляет первый из нового списка."""
    import uuid

    config = alembic_config(migrated_database)
    engine = create_engine(migrated_database)
    user, site, first, second, schedule = [uuid.uuid4() for _ in range(5)]
    try:
        command.downgrade(config, "0010")
        from loadwatch.models import Scenario

        with Session(engine) as session:
            session.add(User(id=user, email="seq@example.com", password_hash="x"))
            session.flush()
            session.add(Site(id=site, owner_id=user, name="s", url="https://seq.example"))
            session.flush()
            for scenario in [first, second]:
                session.add(
                    Scenario(id=scenario, site_id=site, name=str(scenario), load_profile={})
                )
            session.commit()
        with engine.begin() as db:
            db.execute(
                text(
                    "INSERT INTO schedules (id, site_id, scenario_id, cron, timezone, enabled, created_at, updated_at) VALUES (:id, :site, :scenario, '0 3 * * *', 'UTC', true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"id": schedule, "site": site, "scenario": first},
            )
        command.upgrade(config, "head")
        columns = {column["name"]: column for column in inspect(engine).get_columns("schedules")}
        assert columns["scenario_id"]["nullable"] is True
        assert "ix_schedules_scenario_id" in {
            index["name"] for index in inspect(engine).get_indexes("schedules")
        }
        legacy_fk = next(
            fk
            for fk in inspect(engine).get_foreign_keys("schedules")
            if fk["constrained_columns"] == ["scenario_id"]
        )
        assert legacy_fk["options"]["ondelete"] == "SET NULL"
        with engine.begin() as db:
            assert (
                db.scalar(
                    text("SELECT scenario_id FROM schedules WHERE id = :id"), {"id": schedule}
                )
                == first
            )
            assert db.execute(
                text(
                    "SELECT scenario_id, position FROM schedule_scenarios WHERE schedule_id = :id"
                ),
                {"id": schedule},
            ).one() == (first, 0)
            db.execute(
                text("UPDATE schedule_scenarios SET position = 1 WHERE schedule_id = :id"),
                {"id": schedule},
            )
            db.execute(
                text("INSERT INTO schedule_scenarios VALUES (:id, :scenario, 0)"),
                {"id": schedule, "scenario": second},
            )
        command.downgrade(config, "0010")
        with engine.connect() as db:
            assert (
                db.scalar(
                    text("SELECT scenario_id FROM schedules WHERE id = :id"), {"id": schedule}
                )
                == second
            )
        command.upgrade(config, "head")
        with engine.connect() as db:
            assert (
                db.scalar(
                    text("SELECT scenario_id FROM schedule_scenarios WHERE schedule_id = :id"),
                    {"id": schedule},
                )
                == second
            )
    finally:
        command.upgrade(config, "head")
        with engine.begin() as db:
            db.execute(text("DELETE FROM users WHERE id = :id"), {"id": user})
        engine.dispose()
