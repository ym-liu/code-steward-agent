from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.services.models.explanation import ExplanationState


class EvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    line: int
    claim: str


class AnswerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    summary: str
    usage: str  # the command to run it, "" if unclear
    inputs: list[str]
    outputs: list[str]
    topic: str
    evidence: list[EvidenceResponse]  # lines that back the answer. In notebooks, lines of the code cells joined


class ExplanationResponse(BaseModel):
    state: ExplanationState
    reason: str | None  # why it's skipped or failed
    model: str | None
    created_at: datetime | None
    answer: AnswerResponse | None
