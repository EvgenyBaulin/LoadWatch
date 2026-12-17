"""Подтверждение владения только через TXT-запись в DNS.

Сайты, подтверждённые файлом, остаются подтверждёнными и переводятся на DNS:
ближайшая перепроверка будет искать TXT-запись.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-16 12:00:00.000000+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Имя уже полное: op.f() не даёт соглашению об именах добавить префикс второй раз.
CONSTRAINT = "ck_sites_verification_method"


def upgrade() -> None:
    """Применить ревизию."""
    op.execute("UPDATE sites SET verification_method = 'dns' WHERE verification_method = 'http'")
    op.drop_constraint(op.f(CONSTRAINT), "sites", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT),
        "sites",
        "verification_method IS NULL OR verification_method IN ('dns')",
    )


def downgrade() -> None:
    """Откатить ревизию: способ ``http`` снова допустим, прежние значения не возвращаются."""
    op.drop_constraint(op.f(CONSTRAINT), "sites", type_="check")
    op.create_check_constraint(
        op.f(CONSTRAINT),
        "sites",
        "verification_method IS NULL OR verification_method IN ('dns', 'http')",
    )
