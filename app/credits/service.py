from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import DomainError
from app.credits.models import Account, Operation, Payment
from app.credits.schemas import BalanceResponse, OperationResponse, TopupRequest, TopupResponse


def lock_account(session: Session, user_id: int, *, create: bool = False) -> Account | None:
    if create:
        session.execute(insert(Account).values(user_id=user_id).on_conflict_do_nothing())
    return session.scalar(select(Account).where(Account.user_id == user_id).with_for_update())


def topup(session: Session, payload: TopupRequest) -> TopupResponse:
    with session.begin():
        account = lock_account(session, payload.user_id, create=True)
        assert account is not None
        payment_id = session.scalar(
            insert(Payment)
            .values(payment_id=payload.payment_id, user_id=payload.user_id, amount=payload.amount)
            .on_conflict_do_nothing(index_elements=[Payment.payment_id])
            .returning(Payment.payment_id)
        )
        credited = payment_id is not None
        if not credited:
            payment = session.get(Payment, payload.payment_id)
            assert payment is not None
            if payment.user_id != payload.user_id or payment.amount != payload.amount:
                raise DomainError(409, "payment_id already used with different parameters")
        else:
            account.balance += payload.amount
            session.add(
                Operation(
                    user_id=payload.user_id,
                    kind="topup",
                    amount=payload.amount,
                    payment_id=payload.payment_id,
                )
            )
        result = TopupResponse(**payload.model_dump(), balance=account.balance, credited=credited)
    return result


def get_balance(session: Session, user_id: int) -> BalanceResponse:
    with session.begin():
        # Writers lock this same row. Keep balance and history consistent at READ COMMITTED.
        account = session.scalar(
            select(Account).where(Account.user_id == user_id).with_for_update(read=True)
        )
        if account is None:
            return BalanceResponse(user_id=user_id, balance=0, operations=[])
        operations = session.scalars(
            select(Operation)
            .where(Operation.user_id == user_id)
            .order_by(Operation.created_at, Operation.id)
        )
        return BalanceResponse(
            user_id=user_id,
            balance=account.balance,
            operations=[OperationResponse.model_validate(operation) for operation in operations],
        )
