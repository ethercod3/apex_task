from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        CheckConstraint("balance >= 0 AND balance = trunc(balance)", name="valid_balance"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    balance: Mapped[Decimal] = mapped_column(Numeric(), nullable=False, server_default="0")


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("amount > 0", name="positive_amount"),)

    payment_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("accounts.user_id"), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)


class Operation(Base):
    __tablename__ = "operations"
    __table_args__ = (
        UniqueConstraint("generation_id", "kind"),
        CheckConstraint(
            "(kind = 'topup' AND amount > 0 "
            "AND payment_id IS NOT NULL AND generation_id IS NULL) OR "
            "(kind = 'debit' AND amount = -10 "
            "AND payment_id IS NULL AND generation_id IS NOT NULL) OR "
            "(kind = 'refund' AND amount = 10 "
            "AND payment_id IS NULL AND generation_id IS NOT NULL)",
            name="valid_operation",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[int] = mapped_column(ForeignKey("accounts.user_id"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    payment_id: Mapped[str | None] = mapped_column(ForeignKey("payments.payment_id"), unique=True)
    generation_id: Mapped[UUID | None] = mapped_column(ForeignKey("generations.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
