from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

MAX_CREDITS = 2**63 - 1
UserId = Annotated[int, Field(gt=0, le=MAX_CREDITS)]
PaymentId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class TopupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    user_id: UserId
    payment_id: PaymentId
    amount: Annotated[int, Field(gt=0, le=MAX_CREDITS)]


class TopupResponse(BaseModel):
    user_id: int
    payment_id: str
    amount: int
    balance: int
    credited: bool


class OperationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: Literal["topup", "debit", "refund"]
    amount: int
    payment_id: str | None
    generation_id: UUID | None
    created_at: datetime


class BalanceResponse(BaseModel):
    user_id: int
    balance: int
    operations: list[OperationResponse]
