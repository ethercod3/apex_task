from fastapi import APIRouter

from app.core.dependencies import SessionDependency
from app.credits import service
from app.credits.schemas import BalanceResponse, TopupRequest, TopupResponse, UserId

router = APIRouter(tags=["credits"])


@router.post("/topup", response_model=TopupResponse)
def topup(payload: TopupRequest, session: SessionDependency) -> TopupResponse:
    return service.topup(session, payload)


@router.get("/balance", response_model=BalanceResponse)
def balance(user_id: UserId, session: SessionDependency) -> BalanceResponse:
    return service.get_balance(session, user_id)
