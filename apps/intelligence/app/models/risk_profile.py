"""Pydantic models for risk-tolerance profiling."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Questionnaire
# ---------------------------------------------------------------------------


class RiskOptionModel(BaseModel):
    """A single answer option for a risk-profiling question."""

    option_id: str
    label: str
    score: float
    explanation: str


class RiskQuestionModel(BaseModel):
    """A risk-profiling question with its options."""

    question_id: str
    text: str
    dimension: str
    options: list[RiskOptionModel]


class QuestionnaireAnswerRequest(BaseModel):
    """A user's answer to a single question."""

    question_id: str
    option_id: str


class QuestionnaireSubmitRequest(BaseModel):
    """Submit a completed risk-profiling questionnaire."""

    answers: list[QuestionnaireAnswerRequest] = Field(..., min_length=1, max_length=20)


class DimensionScore(BaseModel):
    """Score for a single assessment dimension."""

    dimension: str
    score: float


class QuestionnaireResultResponse(BaseModel):
    """Result from scoring the stated-preference questionnaire."""

    raw_score: float
    stated_risk_score: float
    stated_band: str
    dimension_scores: list[DimensionScore]


# ---------------------------------------------------------------------------
# Revealed preference
# ---------------------------------------------------------------------------


class BehaviorEventModel(BaseModel):
    """A behavioral signal for revealed-preference inference."""

    event_type: str
    occurred_at: datetime
    amount: float = 0.0
    vault_risk_tier: str = "unknown"
    metadata: dict[str, Any] = Field(default_factory=dict)


class BehaviorInputModel(BaseModel):
    """Behavioral signals for a user."""

    vault_choices: list[BehaviorEventModel] = Field(default_factory=list)
    deposit_events: list[BehaviorEventModel] = Field(default_factory=list)
    withdrawal_events: list[BehaviorEventModel] = Field(default_factory=list)
    vault_moves: list[BehaviorEventModel] = Field(default_factory=list)
    portfolio_value_snapshots: list[BehaviorEventModel] = Field(default_factory=list)


class RevealedPreferenceResponse(BaseModel):
    """Inferred risk preference from actual behavior."""

    revealed_score: float
    revealed_band: str
    confidence: float
    signal_count: int
    signals: dict[str, float]
    reasoning: str


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------


class RiskProfileResponse(BaseModel):
    """Authoritative risk-tolerance profile."""

    user_id: str
    risk_score: float
    risk_band: str
    stated_score: float
    stated_band: str
    revealed_score: float
    revealed_band: str
    revealed_confidence: float
    divergence_detected: bool
    explanation: str
    created_at: datetime
    updated_at: datetime
    version: int


class RiskProfileSnapshotResponse(BaseModel):
    """Historical snapshot of a risk profile."""

    snapshot_id: str
    user_id: str
    risk_score: float
    risk_band: str
    version: int
    recorded_at: datetime
    reason: str


class ProfileReEvaluateRequest(BaseModel):
    """Request to re-evaluate a user's risk profile with new behavioural data."""

    behavior: BehaviorInputModel


class FullProfileRequest(BaseModel):
    """Complete profiling request: questionnaire answers + behavioural data."""

    answers: list[QuestionnaireAnswerRequest] = Field(..., min_length=1, max_length=20)
    behavior: BehaviorInputModel


class FullProfileResponse(BaseModel):
    """Complete profiling result: questionnaire result, revealed preference, reconciled profile."""

    questionnaire: QuestionnaireResultResponse
    revealed: RevealedPreferenceResponse
    profile: RiskProfileResponse
    llm_prompt: str | None = None
