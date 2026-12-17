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
    assert script.get_heads() == ["0010"]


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
