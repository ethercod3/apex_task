from uuid import UUID

from fastapi import APIRouter

from app.core.dependencies import SessionDependency
from app.generations import service
from app.generations.schemas import CompleteRequest, GenerationRequest, GenerationResponse

router = APIRouter(prefix="/generations", tags=["generations"])


@router.post("", response_model=GenerationResponse, status_code=201)
def create(payload: GenerationRequest, session: SessionDependency) -> GenerationResponse:
    return service.create_generation(session, payload.user_id)


@router.post("/{generation_id}/complete", response_model=GenerationResponse)
def complete(
    generation_id: UUID, payload: CompleteRequest, session: SessionDependency
) -> GenerationResponse:
    return service.complete_generation(session, generation_id, payload.ok)
