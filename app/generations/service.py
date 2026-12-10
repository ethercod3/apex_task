from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.credits.models import Operation
from app.credits.service import lock_account
from app.generations.models import Generation
from app.generations.schemas import GenerationResponse

GENERATION_COST = 10


def create_generation(session: Session, user_id: int) -> GenerationResponse:
    with session.begin():
        account = lock_account(session, user_id)
        if account is None or account.balance < GENERATION_COST:
            raise DomainError(402, "Insufficient credits")
        account.balance -= GENERATION_COST
        generation = Generation(user_id=user_id, status="pending")
        session.add(generation)
        session.flush()
        session.add(
            Operation(
                user_id=user_id, kind="debit", amount=-GENERATION_COST, generation_id=generation.id
            )
        )
        result = GenerationResponse.model_validate(generation)
    return result


def complete_generation(session: Session, generation_id: UUID, ok: bool) -> GenerationResponse:
    target_status = "done" if ok else "failed"
    with session.begin():
        generation = session.scalar(
            select(Generation).where(Generation.id == generation_id).with_for_update()
        )
        if generation is None:
            raise DomainError(404, "Generation not found")
        if generation.status == target_status:
            return GenerationResponse.model_validate(generation)
        if generation.status != "pending":
            raise DomainError(409, "Generation already completed with a different result")
        if not ok:
            account = lock_account(session, generation.user_id)
            assert account is not None
            account.balance += GENERATION_COST
            session.add(
                Operation(
                    user_id=generation.user_id,
                    kind="refund",
                    amount=GENERATION_COST,
                    generation_id=generation.id,
                )
            )
        generation.status = target_status
        result = GenerationResponse.model_validate(generation)
    return result
