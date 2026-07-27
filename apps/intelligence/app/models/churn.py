"""Pydantic models for churn prediction and retention interventions."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class DepositEventData(BaseModel):
    """A deposit or transaction event from the platform."""

    occurred_at: datetime
    amount: float = 0.0
    event_type: str = "deposit"


class ChurnPredictionRequest(BaseModel):
    """Request payload for computing churn risk for a user."""

    user_id: str
    deposits: list[DepositEventData] = Field(default_factory=list)
    engagement_events: list[DepositEventData] = Field(default_factory=list)
    goals_completed: int = 0
    goals_total: int = 0
    streak_current: int = 0
    streak_longest: int = 0
    account_created_at: datetime


class ChurnFeaturesResponse(BaseModel):
    """Extracted leading-indicator features."""

    deposit_frequency_score: float
    deposit_recency_days: int
    deposit_trend: float
    average_deposit_amount: float
    deposit_amount_cv: float
    streak_current: int
    streak_longest: int
    streak_strength: float
    engagement_score: float
    goal_progress_ratio: float
    dormant_score: float
    tenure_days: int
    last_deposit_amount: float
    days_since_last_goal_activity: int


class ChurnPredictionResponse(BaseModel):
    """Churn-risk prediction with explainability."""

    user_id: str
    risk_score: float
    risk_level: str
    features: ChurnFeaturesResponse
    top_risk_factors: list[str]
    explanation: str
    predicted_at: datetime


class InterventionDecisionResponse(BaseModel):
    """Whether an intervention should fire and what type."""

    should_intervene: bool
    intervention_type: str | None = None
    prompt_for_llm: str | None = None


class InterventionRecordRequest(BaseModel):
    """Record an intervention that was sent."""

    user_id: str
    intervention_type: str
    channel: str = "push"
    risk_score_at_send: float = 0.0
    message_summary: str = ""


class InterventionRecordResponse(BaseModel):
    """Stored intervention record."""

    intervention_id: str
    user_id: str
    intervention_type: str
    channel: str
    sent_at: datetime
    risk_score_at_send: float
    message_summary: str
    outcome: str | None = None
    outcome_recorded_at: datetime | None = None


class InterventionOutcomeRequest(BaseModel):
    """Record the outcome of a previously sent intervention."""

    outcome: str  # opened, clicked, converted, dismissed, irrelevant
    notes: str | None = None


class BatchChurnRequest(BaseModel):
    """Request payload for computing churn risk for multiple users."""

    users: list[ChurnPredictionRequest] = Field(default_factory=list, max_length=100)


class BatchChurnResponse(BaseModel):
    """Batch churn prediction results."""

    predictions: list[ChurnPredictionResponse]
    summary: dict[str, Any] = Field(default_factory=dict)
