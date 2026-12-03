from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import PlannerDep
from app.api.schemas.library import PlannedFileResponse, PlanPageResponse, PlanResponse
from app.services.models.library import PlanAction, PlannedFile

router = APIRouter(prefix="/library", tags=["library"])


@router.post("/plan", responses={409: {"description": "The library's manifest can't be read"}})
def create_plan(planner: PlannerDep) -> PlanResponse:
    """Plan which files go where in the library, and why. Nothing is copied. Replaces the last plan."""
    plan = planner.build()
    return PlanResponse(id=plan.id, created_at=plan.created_at, counts=plan.counts)


@router.get("/plan", responses={404: {"description": "No plan yet"}})
def get_plan(
    planner: PlannerDep,
    action: Annotated[list[PlanAction] | None, Query(description="Repeat for several. Default: all")] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PlanPageResponse:
    """The latest plan's files, in library order, skipped files last."""
    plan = planner.latest()
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No plan yet: POST /library/plan first")
    files = [file for file in plan.files if action is None or file.action in action]
    return PlanPageResponse(
        id=plan.id,
        created_at=plan.created_at,
        counts=plan.counts,
        items=[_to_response(file) for file in files[offset : offset + limit]],
        total=len(files),
    )


def _to_response(file: PlannedFile) -> PlannedFileResponse:
    return PlannedFileResponse.model_validate(
        {
            **vars(file),
            "unit": file.unit and file.unit.as_posix(),
            "target": file.target and file.target.as_posix(),
        }
    )
