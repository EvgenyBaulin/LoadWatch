"""Упорядоченная последовательность сценариев в расписании.

Revision ID: 0011
Revises: 0010
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Переносит единственный сценарий в упорядоченный список."""
    op.create_table(
        "schedule_scenarios",
        sa.Column("schedule_id", sa.Uuid(), nullable=False),
        sa.Column("scenario_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["schedule_id"],
            ["schedules.id"],
            ondelete="CASCADE",
            name=op.f("fk_schedule_scenarios_schedule_id_schedules"),
        ),
        sa.ForeignKeyConstraint(
            ["scenario_id"],
            ["scenarios.id"],
            ondelete="CASCADE",
            name=op.f("fk_schedule_scenarios_scenario_id_scenarios"),
        ),
        sa.PrimaryKeyConstraint("schedule_id", "scenario_id", name=op.f("pk_schedule_scenarios")),
    )
    op.create_index("ix_schedule_scenarios_scenario_id", "schedule_scenarios", ["scenario_id"])
    op.execute("""
        INSERT INTO schedule_scenarios (schedule_id, scenario_id, position)
        SELECT id, scenario_id, 0 FROM schedules WHERE scenario_id IS NOT NULL
    """)
    op.execute("UPDATE schedules SET enabled = false, next_run_at = NULL WHERE scenario_id IS NULL")
    # scenario_id остаётся для старых процессов и будет удалён в следующем релизе.
    op.add_column("test_runs", sa.Column("schedule_position", sa.Integer(), nullable=True))
    op.drop_index("uq_test_runs_one_active_per_site", table_name="test_runs")
    op.create_index(
        "uq_test_runs_one_active_per_site",
        "test_runs",
        ["site_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )


def downgrade() -> None:
    """Сохраняет первый сценарий и историю лишних запусков как отменённую."""
    op.execute("""
        UPDATE schedules SET scenario_id = (
            SELECT scenario_id FROM schedule_scenarios
            WHERE schedule_id = schedules.id ORDER BY position LIMIT 1
        )
    """)
    op.drop_table("schedule_scenarios")
    op.drop_index("uq_test_runs_one_active_per_site", table_name="test_runs")
    op.execute("""
        WITH ordered AS (
            SELECT id, row_number() OVER (
                PARTITION BY site_id ORDER BY (status = 'running') DESC,
                queued_at, schedule_position, id
            ) AS position FROM test_runs WHERE status IN ('queued', 'running')
        )
        UPDATE test_runs SET status = 'cancelled', finished_at = CURRENT_TIMESTAMP
        WHERE id IN (SELECT id FROM ordered WHERE position > 1)
    """)
    op.drop_column("test_runs", "schedule_position")
    op.create_index(
        "uq_test_runs_one_active_per_site",
        "test_runs",
        ["site_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
