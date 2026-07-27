"""Risk-tolerance profiling endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from slowapi import Limiter
from slowapi.util import get_remote_address

from app.dependencies.auth import verify_jwt
from app.models.risk_profile import (
    BehaviorEventModel,
    BehaviorInputModel,
    DimensionScore,
    FullProfileRequest,
    FullProfileResponse,
    ProfileReEvaluateRequest,
    QuestionnaireAnswerRequest,
    QuestionnaireResultResponse,
    QuestionnaireSubmitRequest,
    RevealedPreferenceResponse,
    RiskProfileResponse,
    RiskProfileSnapshotResponse,
    RiskQuestionModel,
)
from app.services.risk_profiling import (
    BehaviorEvent,
    BehaviorInput,
    QuestionnaireAnswer,
    RiskProfilingService,
    RiskProfile,
    _score_to_band,
)

router = APIRouter(prefix="/intelligence", dependencies=[Depends(verify_jwt)])

_limiter = Limiter(key_func=get_remote_address)
_service = RiskProfilingService()

# In-memory stores — replaced by DB in production
_profile_store: dict[str, RiskProfile] = {}
_snapshot_store: dict[str, list[RiskProfileSnapshotResponse]] = {}


def _behavior_from_model(m: BehaviorInputModel) -> BehaviorInput:
    def _events(evts: list[BehaviorEventModel]) -> list[BehaviorEvent]:
        return [
            BehaviorEvent(
                event_type=e.event_type,
                occurred_at=e.occurred_at,
                amount=e.amount,
                vault_risk_tier=e.vault_risk_tier,
                metadata=e.metadata,
            )
            for e in evts
        ]

    return BehaviorInput(
        user_id="",
        vault_choices=_events(m.vault_choices),
        deposit_events=_events(m.deposit_events),
        withdrawal_events=_events(m.withdrawal_events),
        vault_moves=_events(m.vault_moves),
        portfolio_value_snapshots=_events(m.portfolio_value_snapshots),
    )


def _profile_to_response(profile: RiskProfile) -> RiskProfileResponse:
    return RiskProfileResponse(
        user_id=profile.user_id,
        risk_score=profile.risk_score,
        risk_band=profile.risk_band.value,
        stated_score=profile.stated_score,
        stated_band=profile.stated_band.value,
        revealed_score=profile.revealed_score,
        revealed_band=profile.revealed_band.value,
        revealed_confidence=profile.revealed_confidence,
        divergence_detected=profile.divergence_detected,
        explanation=profile.explanation,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
        version=profile.version,
    )


@router.get("/risk-profile/questions", response_model=list[RiskQuestionModel])
@_limiter.limit("30/minute")
async def get_risk_questions(
    request: Request,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> list[RiskQuestionModel]:
    """Return the risk-profiling questionnaire."""
    questions = _service.get_questions()
    return [
        RiskQuestionModel(
            question_id=q.question_id,
            text=q.text,
            dimension=q.dimension,
            options=[
                {"option_id": o.option_id, "label": o.label, "score": o.score, "explanation": o.explanation}
                for o in q.options
            ],
        )
        for q in questions
    ]


@router.post("/risk-profile/questionnaire", response_model=QuestionnaireResultResponse)
@_limiter.limit("20/minute")
async def submit_questionnaire(
    request: Request,
    body: QuestionnaireSubmitRequest,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> QuestionnaireResultResponse:
    """Score a completed risk-profiling questionnaire."""
    answers = [
        QuestionnaireAnswer(question_id=a.question_id, option_id=a.option_id)
        for a in body.answers
    ]
    result = _service.score_questionnaire(answers)
    return QuestionnaireResultResponse(
        raw_score=result.raw_score,
        stated_risk_score=result.stated_risk_score,
        stated_band=result.stated_band.value,
        dimension_scores=[
            DimensionScore(dimension=d, score=s) for d, s in result.dimension_scores.items()
        ],
    )


@router.post("/risk-profile/revealed", response_model=RevealedPreferenceResponse)
@_limiter.limit("20/minute")
async def infer_revealed_preference(
    request: Request,
    body: BehaviorInputModel,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> RevealedPreferenceResponse:
    """Infer risk tolerance from actual user behaviour."""
    behavior = _behavior_from_model(body)
    revealed = _service.infer_revealed_preference(behavior)
    return RevealedPreferenceResponse(
        revealed_score=revealed.revealed_score,
        revealed_band=_score_to_band(revealed.revealed_score).value,
        confidence=revealed.confidence,
        signal_count=revealed.signal_count,
        signals=revealed.signals,
        reasoning=revealed.reasoning,
    )


@router.post("/risk-profile/complete", response_model=FullProfileResponse)
@_limiter.limit("10/minute")
async def complete_profile(
    request: Request,
    body: FullProfileRequest,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> FullProfileResponse:
    """Complete a full risk-profiling flow: questionnaire + behaviour + reconciliation."""
    user_id = claims.get("sub", "anonymous")

    answers = [
        QuestionnaireAnswer(question_id=a.question_id, option_id=a.option_id)
        for a in body.answers
    ]
    questionnaire = _service.score_questionnaire(answers)

    behavior = _behavior_from_model(body.behavior)
    behavior.user_id = user_id
    revealed = _service.infer_revealed_preference(behavior)

    previous = _profile_store.get(user_id)
    profile = _service.reconcile(user_id, questionnaire, revealed, previous)

    _profile_store[user_id] = profile

    snapshot = RiskProfileSnapshotResponse(
        snapshot_id=str(uuid.uuid4()),
        user_id=user_id,
        risk_score=profile.risk_score,
        risk_band=profile.risk_band.value,
        version=profile.version,
        recorded_at=profile.updated_at,
        reason="initial_assessment",
    )
    _snapshot_store.setdefault(user_id, []).append(snapshot)

    llm_prompt = _service.build_llm_explanation_prompt(profile)

    return FullProfileResponse(
        questionnaire=QuestionnaireResultResponse(
            raw_score=questionnaire.raw_score,
            stated_risk_score=questionnaire.stated_risk_score,
            stated_band=questionnaire.stated_band.value,
            dimension_scores=[
                DimensionScore(dimension=d, score=s)
                for d, s in questionnaire.dimension_scores.items()
            ],
        ),
        revealed=RevealedPreferenceResponse(
            revealed_score=revealed.revealed_score,
            revealed_band=_score_to_band(revealed.revealed_score).value,
            confidence=revealed.confidence,
            signal_count=revealed.signal_count,
            signals=revealed.signals,
            reasoning=revealed.reasoning,
        ),
        profile=_profile_to_response(profile),
        llm_prompt=llm_prompt,
    )


@router.get("/risk-profile/{user_id}", response_model=RiskProfileResponse)
@_limiter.limit("30/minute")
async def get_risk_profile(
    request: Request,
    user_id: str,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> RiskProfileResponse:
    """Retrieve a user's current risk-tolerance profile."""
    profile = _profile_store.get(user_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Risk profile not found")
    return _profile_to_response(profile)


@router.post("/risk-profile/{user_id}/reevaluate", response_model=RiskProfileResponse)
@_limiter.limit("10/minute")
async def reevaluate_profile(
    request: Request,
    user_id: str,
    body: ProfileReEvaluateRequest,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> RiskProfileResponse:
    """Re-evaluate a user's risk profile with new behavioural data.

    This keeps the stated preference from the previous assessment and
    updates the revealed component, producing a new reconciled profile.
    """
    previous = _profile_store.get(user_id)
    if previous is None:
        raise HTTPException(status_code=404, detail="Risk profile not found. Complete initial assessment first.")

    behavior = _behavior_from_model(body.behavior)
    behavior.user_id = user_id
    revealed = _service.infer_revealed_preference(behavior)

    stated = QuestionnaireAnswer
    from app.services.risk_profiling import QuestionnaireResult, RiskBand

    synth_stated = QuestionnaireResult(
        answers=[],
        raw_score=previous.stated_score,
        dimension_scores={},
        stated_risk_score=previous.stated_score,
        stated_band=_score_to_band(previous.stated_score),
    )

    profile = _service.reconcile(user_id, synth_stated, revealed, previous)
    _profile_store[user_id] = profile

    snapshot = RiskProfileSnapshotResponse(
        snapshot_id=str(uuid.uuid4()),
        user_id=user_id,
        risk_score=profile.risk_score,
        risk_band=profile.risk_band.value,
        version=profile.version,
        recorded_at=profile.updated_at,
        reason="behavioural_reevaluation",
    )
    _snapshot_store.setdefault(user_id, []).append(snapshot)

    return _profile_to_response(profile)


@router.get("/risk-profile/{user_id}/history", response_model=list[RiskProfileSnapshotResponse])
@_limiter.limit("30/minute")
async def get_profile_history(
    request: Request,
    user_id: str,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> list[RiskProfileSnapshotResponse]:
    """Retrieve the historical snapshots of a user's risk profile."""
    return _snapshot_store.get(user_id, [])


@router.get("/risk-profile/{user_id}/optimizer-input", response_model=RiskProfileResponse)
@_limiter.limit("30/minute")
async def get_optimizer_input(
    request: Request,
    user_id: str,
    claims: dict[str, Any] = Depends(verify_jwt),
) -> RiskProfileResponse:
    """Return the authoritative risk profile for consumption by the yield optimizer.

    This is a dedicated endpoint so the optimization engine has one clear
    interface for obtaining the user's risk ceiling.
    """
    profile = _profile_store.get(user_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Risk profile not found")
    return _profile_to_response(profile)
