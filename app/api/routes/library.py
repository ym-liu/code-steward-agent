from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import LibraryWriterDep, PlannerDep
from app.api.schemas.library import (
    LibraryRunListResponse,
    LibraryRunResponse,
    PlannedFileResponse,
    PlanPageResponse,
    PlanResponse,
    RunAcceptedResponse,
    RunRequest,
    UndoResponse,
    WriterStatusResponse,
)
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


@router.post(
    "/runs",
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        404: {"description": "Not the latest plan"},
        409: {"description": "A run is in progress, or the library changed since the plan"},
        503: {"description": "git isn't installed"},
    },
)
def create_run(planner: PlannerDep, writer: LibraryWriterDep, body: RunRequest) -> RunAcceptedResponse:
    """Copy the plan's files into the library, in the background, as one git commit. Follow it on GET /library/runs.

    Files that changed since the plan are skipped. Your original files are only read.
    """
    plan = planner.latest()
    if plan is None or plan.id != body.plan_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not the latest plan: POST /library/plan for a new one")
    writer.start_run(plan)
    return RunAcceptedResponse(plan_id=plan.id)


@router.get("/runs")
def list_runs(writer: LibraryWriterDep) -> LibraryRunListResponse:
    """The run in progress, if any, and past runs from the library's git log, newest first."""
    return LibraryRunListResponse(
        status=WriterStatusResponse.model_validate(writer.status()),
        items=[LibraryRunResponse.model_validate(run) for run in writer.list_runs()],
    )


@router.post(
    "/runs/{commit}/undo",
    responses={
        404: {"description": "No such run"},
        409: {"description": "A run is in progress, already undone, or a later run changed the same files"},
        503: {"description": "git isn't installed"},
    },
)
def undo_run(writer: LibraryWriterDep, commit: str) -> UndoResponse:
    """Undo a run with `git revert`: its copies and the manifest go back. Nothing outside the library changes."""
    return UndoResponse(commit=writer.undo(commit))


def _to_response(file: PlannedFile) -> PlannedFileResponse:
    return PlannedFileResponse.model_validate(
        {
            **vars(file),
            "unit": file.unit and file.unit.as_posix(),
            "target": file.target and file.target.as_posix(),
        }
    )
