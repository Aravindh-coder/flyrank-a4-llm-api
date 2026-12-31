"""The contract: exactly what goes in and what comes out (copied from JOB-CARD.md)."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["work", "personal", "errands", "learning", "other"]
Priority = Literal["low", "normal", "high"]


class TriageInput(BaseModel):
    """What the client sends."""
    text: str = Field(min_length=1, max_length=500,
                      examples=["Finish the quarterly report for my manager by tomorrow"])


class TriageResult(BaseModel):
    """What the model must return. Anything else is rejected."""
    model_config = ConfigDict(extra="forbid")  # no surprise extra fields allowed

    category: Category
    priority: Priority
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str = Field(min_length=1, max_length=200)


# Stub mode answer: satisfies the schema without calling any model.
STUB_RESULT = TriageResult(category="work", priority="normal", confidence=0.5,
                           reason="Stub mode: this is a fixed answer, no model was called.")


# Kill-switch answer (LLM_ENABLED=false): safe, deterministic, and honest about it.
FALLBACK_RESULT = TriageResult(category="other", priority="normal", confidence=0.0,
                               reason="AI triage is switched off, so default values were used.")
