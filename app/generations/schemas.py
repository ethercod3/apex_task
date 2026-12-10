from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StrictBool

from app.credits.schemas import UserId


class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    user_id: UserId


class CompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ok: StrictBool


class GenerationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: int
    status: Literal["pending", "done", "failed"]
    created_at: datetime
