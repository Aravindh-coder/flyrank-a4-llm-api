"""POST /tasks/triage — the AI endpoint."""
from fastapi import APIRouter

from src.llm import config
from src.llm.client import ask_model
from src.llm.prompts import build_messages
from src.llm.schema import STUB_RESULT, TriageInput, TriageResult

router = APIRouter(tags=["AI triage"])


@router.post("/tasks/triage", summary="AI: categorise and prioritise a task")
def triage(body: TriageInput):
    """Reads a free-text task and returns its category, priority, confidence and a reason.

    Bad input (missing `text`, wrong type, empty or over 500 characters) gets **400**
    before any model is called.
    """
    if config.stub_mode():
        return STUB_RESULT
    raw = ask_model(build_messages(body.text))
    return {"raw_model_output": raw}  # Stage 2 only: Stage 3 validates this properly
