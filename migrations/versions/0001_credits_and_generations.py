"""Create accounts, payments, generations and an immutable operation history."""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("user_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("balance", sa.Numeric(), server_default="0", nullable=False),
        sa.CheckConstraint("balance >= 0 AND balance = trunc(balance)", name="valid_balance"),
        sa.PrimaryKeyConstraint("user_id"),
    )
    op.create_table(
        "payments",
        sa.Column("payment_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("amount > 0", name="positive_amount"),
        sa.ForeignKeyConstraint(["user_id"], ["accounts.user_id"]),
        sa.PrimaryKeyConstraint("payment_id"),
    )
    op.create_table(
        "generations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), server_default="pending", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("status IN ('pending', 'done', 'failed')", name="valid_status"),
        sa.ForeignKeyConstraint(["user_id"], ["accounts.user_id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "operations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("payment_id", sa.String(128), nullable=True),
        sa.Column("generation_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "(kind = 'topup' AND amount > 0 "
            "AND payment_id IS NOT NULL AND generation_id IS NULL) OR "
            "(kind = 'debit' AND amount = -10 "
            "AND payment_id IS NULL AND generation_id IS NOT NULL) OR "
            "(kind = 'refund' AND amount = 10 "
            "AND payment_id IS NULL AND generation_id IS NOT NULL)",
            name="valid_operation",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["accounts.user_id"]),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.payment_id"]),
        sa.ForeignKeyConstraint(["generation_id"], ["generations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("payment_id"),
        sa.UniqueConstraint("generation_id", "kind"),
    )
    op.create_index("ix_operations_user_id", "operations", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_operations_user_id", table_name="operations")
    op.drop_table("operations")
    op.drop_table("generations")
    op.drop_table("payments")
    op.drop_table("accounts")
