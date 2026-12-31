"""POST /tasks/triage — the AI endpoint."""
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from src.llm import config
from src.llm.client import ModelRejected, ModelTimeout, ModelUnavailable
from src.llm.schema import FALLBACK_RESULT, STUB_RESULT, TriageInput, TriageResult
from src.llm.triage import TriageFailed, run_triage

router = APIRouter(tags=["AI triage"])


class ErrorMessage(BaseModel):
    error: str


@router.post(
    "/tasks/triage",
    response_model=TriageResult,
    summary="AI: categorise and prioritise a task",
    responses={400: {"model": ErrorMessage, "description": "Invalid input (no model call made)"},
               422: {"model": ErrorMessage, "description": "The model failed to give a valid answer"},
               502: {"model": ErrorMessage, "description": "The provider rejected our key/model (not retried)"},
               503: {"model": ErrorMessage, "description": "Provider busy, failing or unreachable"},
               504: {"model": ErrorMessage, "description": "The model was too slow (timeout)"}},
)
def triage(body: TriageInput):
    """Reads a free-text task and returns its category, priority, confidence and a reason.

    Bad input (missing `text`, wrong type, empty or over 500 characters) gets **400**
    before any model is called. The model's answer is always checked against the
    schema; raw model text is never returned.
    """
    if not config.llm_enabled():          # kill switch: no model call at all
        return JSONResponse(content=FALLBACK_RESULT.model_dump(), headers={"X-AI-Status": "disabled"})
    if config.stub_mode():
        return STUB_RESULT
    try:
        return run_triage(body.text)
    except TriageFailed as exc:
        return error(422, "The AI could not produce a valid answer for this task. "
                          f"It has been logged for review. Reason: {exc}")
    except ModelTimeout as exc:
        return error(504, f"{exc} Please try again later.")
    except ModelUnavailable as exc:
        return error(503, str(exc))
    except ModelRejected as exc:
        return error(502, str(exc))


def error(status: int, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": message})
