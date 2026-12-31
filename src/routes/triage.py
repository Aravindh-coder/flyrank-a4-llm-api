"""POST /tasks/triage — the AI endpoint."""
from fastapi import APIRouter

from src.llm import config
from src.llm.schema import STUB_RESULT, TriageInput, TriageResult

router = APIRouter(tags=["AI triage"])


@router.post("/tasks/triage", response_model=TriageResult, summary="AI: categorise and prioritise a task")
def triage(body: TriageInput):
    """Reads a free-text task and returns its category, priority, confidence and a reason.

    Bad input (missing `text`, wrong type, empty or over 500 characters) gets **400**
    before any model is called.
    """
    if config.stub_mode():
        return STUB_RESULT
    return STUB_RESULT  # the real model call arrives in Stage 2
