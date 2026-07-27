"""Churn prediction and retention intervention endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.dependencies.auth import verify_jwt
from app.models.churn import (
    BatchChurnRequest,
    BatchChurnResponse,
    ChurnPredictionRequest,
    ChurnPredictionResponse,
    InterventionDecisionResponse,
    InterventionOutcomeRequest,
    InterventionRecordRequest,
    InterventionRecordResponse,
)
from app.services.churn_prediction import (
    ChurnPredictionService,
    ChurnRiskLevel,
    DepositEvent,
    InterventionRecord,
)

router = APIRouter(prefix="/intelligence", dependencies=[Depends(verify_jwt)])

_limiter = Limiter(key_func=get_remote_address)
_churn_service = ChurnPredictionService()

# In-memory store for intervention records — replaced by DB in production
_intervention_store: dict[str, list[InterventionRecord]] = {}


def _prediction_to_response(prediction: Any) -> ChurnPredictionResponse:
    return ChurnPredictionResponse(
        user_id=prediction.user_id,
        risk_score=prediction.risk_score,
        risk_level=prediction.risk_level.value,
        features=prediction.features.__dict__,
        top_risk_factors=prediction.top_risk_factors,
        explanation=prediction.explanation,
        predicted_at=prediction.predicted_at,
    )


@router.post("/churn/predict", response_model=ChurnPredictionResponse)
@_limiter.limit("30/minute")
async def predict_churn(
    request: Request,
    body: ChurnPredictionRequest,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> ChurnPredictionResponse:
    """Compute churn-risk prediction for a single user."""
    deposits = [
        DepositEvent(occurred_at=d.occurred_at, amount=d.amount, event_type=d.event_type)
        for d in body.deposits
    ]
    engagement = [
        DepositEvent(occurred_at=e.occurred_at, amount=e.amount, event_type=e.event_type)
        for e in body.engagement_events
    ]
    prediction = _churn_service.predict(
        user_id=body.user_id,
        deposits=deposits,
        engagement_events=engagement,
        goals_completed=body.goals_completed,
        goals_total=body.goals_total,
        streak_current=body.streak_current,
        streak_longest=body.streak_longest,
        account_created_at=body.account_created_at,
    )
    return _prediction_to_response(prediction)


@router.post("/churn/batch", response_model=BatchChurnResponse)
@_limiter.limit("10/minute")
async def batch_predict_churn(
    request: Request,
    body: BatchChurnRequest,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> BatchChurnResponse:
    """Compute churn-risk predictions for multiple users."""
    predictions: list[ChurnPredictionResponse] = []
    level_counts: dict[str, int] = {level.value: 0 for level in ChurnRiskLevel}

    for user in body.users:
        deposits = [
            DepositEvent(occurred_at=d.occurred_at, amount=d.amount, event_type=d.event_type)
            for d in user.deposits
        ]
        engagement = [
            DepositEvent(occurred_at=e.occurred_at, amount=e.amount, event_type=e.event_type)
            for e in user.engagement_events
        ]
        prediction = _churn_service.predict(
            user_id=user.user_id,
            deposits=deposits,
            engagement_events=engagement,
            goals_completed=user.goals_completed,
            goals_total=user.goals_total,
            streak_current=user.streak_current,
            streak_longest=user.streak_longest,
            account_created_at=user.account_created_at,
        )
        predictions.append(_prediction_to_response(prediction))
        level_counts[prediction.risk_level.value] += 1

    return BatchChurnResponse(
        predictions=predictions,
        summary={"total": len(predictions), "by_level": level_counts},
    )


@router.post("/churn/intervention-decision", response_model=InterventionDecisionResponse)
@_limiter.limit("30/minute")
async def intervention_decision(
    request: Request,
    body: ChurnPredictionRequest,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> InterventionDecisionResponse:
    """Decide whether to send a retention intervention and generate the LLM prompt."""
    deposits = [
        DepositEvent(occurred_at=d.occurred_at, amount=d.amount, event_type=d.event_type)
        for d in body.deposits
    ]
    engagement = [
        DepositEvent(occurred_at=e.occurred_at, amount=e.amount, event_type=e.event_type)
        for e in body.engagement_events
    ]
    prediction = _churn_service.predict(
        user_id=body.user_id,
        deposits=deposits,
        engagement_events=engagement,
        goals_completed=body.goals_completed,
        goals_total=body.goals_total,
        streak_current=body.streak_current,
        streak_longest=body.streak_longest,
        account_created_at=body.account_created_at,
    )

    recent = _intervention_store.get(body.user_id, [])
    should = _churn_service.should_trigger_intervention(prediction, recent)

    if not should:
        return InterventionDecisionResponse(should_intervene=False)

    intervention_type = _churn_service.select_intervention_type(prediction, recent)
    prompt = _churn_service.build_intervention_prompt(prediction, intervention_type)

    return InterventionDecisionResponse(
        should_intervene=True,
        intervention_type=intervention_type,
        prompt_for_llm=prompt,
    )


@router.post("/churn/interventions", response_model=InterventionRecordResponse)
@_limiter.limit("20/minute")
async def record_intervention(
    request: Request,
    body: InterventionRecordRequest,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> InterventionRecordResponse:
    """Record that a retention intervention was sent."""
    record = InterventionRecord(
        intervention_id=str(uuid.uuid4()),
        user_id=body.user_id,
        intervention_type=body.intervention_type,
        channel=body.channel,
        sent_at=datetime.now(timezone.utc),
        risk_score_at_send=body.risk_score_at_send,
        message_summary=body.message_summary,
    )
    _intervention_store.setdefault(body.user_id, []).append(record)

    return InterventionRecordResponse(
        intervention_id=record.intervention_id,
        user_id=record.user_id,
        intervention_type=record.intervention_type,
        channel=record.channel,
        sent_at=record.sent_at,
        risk_score_at_send=record.risk_score_at_send,
        message_summary=record.message_summary,
        outcome=record.outcome,
        outcome_recorded_at=record.outcome_recorded_at,
    )


@router.patch("/churn/interventions/{intervention_id}/outcome", response_model=InterventionRecordResponse)
@_limiter.limit("20/minute")
async def record_intervention_outcome(
    request: Request,
    intervention_id: str,
    body: InterventionOutcomeRequest,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> InterventionRecordResponse:
    """Record the outcome of a previously sent intervention."""
    for records in _intervention_store.values():
        for record in records:
            if record.intervention_id == intervention_id:
                record.outcome = body.outcome
                record.outcome_recorded_at = datetime.now(timezone.utc)
                return InterventionRecordResponse(
                    intervention_id=record.intervention_id,
                    user_id=record.user_id,
                    intervention_type=record.intervention_type,
                    channel=record.channel,
                    sent_at=record.sent_at,
                    risk_score_at_send=record.risk_score_at_send,
                    message_summary=record.message_summary,
                    outcome=record.outcome,
                    outcome_recorded_at=record.outcome_recorded_at,
                )
    raise HTTPException(status_code=404, detail="Intervention not found")


@router.get("/churn/interventions/{user_id}", response_model=list[InterventionRecordResponse])
@_limiter.limit("30/minute")
async def get_user_interventions(
    request: Request,
    user_id: str,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> list[InterventionRecordResponse]:
    """Retrieve intervention history for a user."""
    records = _intervention_store.get(user_id, [])
    return [
        InterventionRecordResponse(
            intervention_id=r.intervention_id,
            user_id=r.user_id,
            intervention_type=r.intervention_type,
            channel=r.channel,
            sent_at=r.sent_at,
            risk_score_at_send=r.risk_score_at_send,
            message_summary=r.message_summary,
            outcome=r.outcome,
            outcome_recorded_at=r.outcome_recorded_at,
        )
        for r in records
    ]
