from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.services.churn_prediction import (
    ChurnFeatures,
    ChurnPrediction,
    ChurnPredictionService,
    ChurnRiskLevel,
    DepositEvent,
    InterventionRecord,
)


def _event(occurred_at: datetime, amount: float = 100.0, event_type: str = "deposit") -> DepositEvent:
    return DepositEvent(occurred_at=occurred_at, amount=amount, event_type=event_type)


_now = datetime(2026, 7, 27, tzinfo=timezone.utc)
_account_created = _now - timedelta(days=180)


# ------------------------------------------------------------------
# Risk scoring
# ------------------------------------------------------------------


def test_low_risk_for_active_user_with_regular_deposits() -> None:
    service = ChurnPredictionService()
    deposits = [
        _event(_now - timedelta(days=i * 7), 100.0)
        for i in range(8)
    ]

    prediction = service.predict(
        user_id="user-active",
        deposits=deposits,
        engagement_events=[_event(_now - timedelta(days=1), event_type="engagement")],
        goals_completed=2,
        goals_total=3,
        streak_current=6,
        streak_longest=8,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.risk_level == ChurnRiskLevel.LOW
    assert prediction.risk_score < 0.25
    assert prediction.user_id == "user-active"
    assert len(prediction.top_risk_factors) == 0


def test_critical_risk_for_long_dormant_user() -> None:
    service = ChurnPredictionService()
    deposits = [
        _event(_now - timedelta(days=150), 50.0),
        _event(_now - timedelta(days=180), 50.0),
    ]

    prediction = service.predict(
        user_id="user-dormant",
        deposits=deposits,
        engagement_events=[],
        goals_completed=0,
        goals_total=3,
        streak_current=0,
        streak_longest=0,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.risk_level == ChurnRiskLevel.CRITICAL
    assert prediction.risk_score >= 0.75
    assert "dormancy" in prediction.explanation.lower() or "No deposit" in prediction.explanation


def test_high_risk_for_declining_user() -> None:
    service = ChurnPredictionService()
    deposits = [
        _event(_now - timedelta(days=35), 100.0),
        _event(_now - timedelta(days=65), 100.0),
        _event(_now - timedelta(days=95), 100.0),
    ]

    prediction = service.predict(
        user_id="user-declining",
        deposits=deposits,
        engagement_events=[],
        goals_completed=0,
        goals_total=2,
        streak_current=0,
        streak_longest=3,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.risk_level in (ChurnRiskLevel.HIGH, ChurnRiskLevel.CRITICAL)


def test_medium_risk_for_moderate_user() -> None:
    service = ChurnPredictionService()
    deposits = [
        _event(_now - timedelta(days=10), 100.0),
        _event(_now - timedelta(days=25), 100.0),
    ]

    prediction = service.predict(
        user_id="user-moderate",
        deposits=deposits,
        engagement_events=[_event(_now - timedelta(days=8), event_type="engagement")],
        goals_completed=1,
        goals_total=3,
        streak_current=2,
        streak_longest=4,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.risk_level == ChurnRiskLevel.MEDIUM


def test_no_deposits_gives_high_risk() -> None:
    service = ChurnPredictionService()

    prediction = service.predict(
        user_id="user-no-deposits",
        deposits=[],
        engagement_events=[],
        goals_completed=0,
        goals_total=0,
        streak_current=0,
        streak_longest=0,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.risk_level in (ChurnRiskLevel.HIGH, ChurnRiskLevel.CRITICAL)
    assert prediction.features.deposit_frequency_score == 0.0


# ------------------------------------------------------------------
# Feature extraction
# ------------------------------------------------------------------


def test_deposit_trend_positive_when_amounts_grow() -> None:
    service = ChurnPredictionService()
    deposits = [
        _event(_now - timedelta(days=50), 50.0),
        _event(_now - timedelta(days=40), 50.0),
        _event(_now - timedelta(days=30), 100.0),
        _event(_now - timedelta(days=20), 100.0),
    ]

    prediction = service.predict(
        user_id="user-growing",
        deposits=deposits,
        engagement_events=[],
        goals_completed=1,
        goals_total=2,
        streak_current=3,
        streak_longest=3,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.features.deposit_trend > 0


def test_deposit_trend_negative_when_amounts_shrink() -> None:
    service = ChurnPredictionService()
    deposits = [
        _event(_now - timedelta(days=50), 100.0),
        _event(_now - timedelta(days=40), 100.0),
        _event(_now - timedelta(days=30), 50.0),
        _event(_now - timedelta(days=20), 50.0),
    ]

    prediction = service.predict(
        user_id="user-shrinking",
        deposits=deposits,
        engagement_events=[],
        goals_completed=1,
        goals_total=2,
        streak_current=1,
        streak_longest=3,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.features.deposit_trend < 0


def test_streak_strength_computed_correctly() -> None:
    service = ChurnPredictionService()

    prediction = service.predict(
        user_id="user-streak",
        deposits=[_event(_now - timedelta(days=2), 50.0)],
        engagement_events=[],
        goals_completed=0,
        goals_total=1,
        streak_current=4,
        streak_longest=10,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.features.streak_current == 4
    assert prediction.features.streak_longest == 10
    assert 0.0 < prediction.features.streak_strength <= 1.0


def test_tenure_days_computed_from_account_creation() -> None:
    service = ChurnPredictionService()

    prediction = service.predict(
        user_id="user-tenure",
        deposits=[_event(_now - timedelta(days=10), 50.0)],
        engagement_events=[],
        goals_completed=0,
        goals_total=0,
        streak_current=0,
        streak_longest=0,
        account_created_at=_now - timedelta(days=365),
        now=_now,
    )

    assert prediction.features.tenure_days == 365


def test_dormant_score_high_when_no_recent_deposits() -> None:
    service = ChurnPredictionService()
    deposits = [_event(_now - timedelta(days=60), 100.0)]

    prediction = service.predict(
        user_id="user-dormant-score",
        deposits=deposits,
        engagement_events=[],
        goals_completed=0,
        goals_total=1,
        streak_current=0,
        streak_longest=0,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.features.dormant_score >= 0.5


# ------------------------------------------------------------------
# Risk factors and explanation
# ------------------------------------------------------------------


def test_top_risk_factors_populated_for_risky_user() -> None:
    service = ChurnPredictionService()
    deposits = [_event(_now - timedelta(days=50), 100.0)]

    prediction = service.predict(
        user_id="user-factors",
        deposits=deposits,
        engagement_events=[],
        goals_completed=0,
        goals_total=2,
        streak_current=0,
        streak_longest=5,
        account_created_at=_account_created,
        now=_now,
    )

    assert len(prediction.top_risk_factors) > 0
    assert isinstance(prediction.top_risk_factors[0], str)


def test_explanation_contains_risk_level_description() -> None:
    service = ChurnPredictionService()

    prediction = service.predict(
        user_id="user-explain",
        deposits=[],
        engagement_events=[],
        goals_completed=0,
        goals_total=0,
        streak_current=0,
        streak_longest=0,
        account_created_at=_account_created,
        now=_now,
    )

    assert "risk" in prediction.explanation.lower() or "deposit" in prediction.explanation.lower()


def test_low_risk_user_has_empty_risk_factors() -> None:
    service = ChurnPredictionService()
    deposits = [
        _event(_now - timedelta(days=i * 7), 100.0)
        for i in range(10)
    ]

    prediction = service.predict(
        user_id="user-clean",
        deposits=deposits,
        engagement_events=[
            _event(_now - timedelta(days=1), event_type="engagement"),
            _event(_now - timedelta(days=3), event_type="engagement"),
            _event(_now - timedelta(days=5), event_type="engagement"),
        ],
        goals_completed=3,
        goals_total=3,
        streak_current=8,
        streak_longest=10,
        account_created_at=_account_created,
        now=_now,
    )

    assert prediction.top_risk_factors == []


# ------------------------------------------------------------------
# Intervention triggering
# ------------------------------------------------------------------


def test_no_intervention_for_low_risk() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="user-low",
        risk_score=0.1,
        risk_level=ChurnRiskLevel.LOW,
        features=ChurnFeatures(
            deposit_frequency_score=0.9,
            deposit_recency_days=3,
            deposit_trend=0.2,
            average_deposit_amount=100.0,
            deposit_amount_cv=0.1,
            streak_current=6,
            streak_longest=8,
            streak_strength=0.8,
            engagement_score=0.8,
            goal_progress_ratio=1.0,
            dormant_score=0.1,
            tenure_days=180,
            last_deposit_amount=100.0,
            days_since_last_goal_activity=5,
        ),
        top_risk_factors=[],
        explanation="Healthy.",
    )

    assert service.should_trigger_intervention(prediction, []) is False


def test_intervention_triggered_for_high_risk() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="user-high",
        risk_score=0.65,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.2,
            deposit_recency_days=35,
            deposit_trend=-0.5,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.3,
            streak_current=0,
            streak_longest=4,
            streak_strength=0.15,
            engagement_score=0.1,
            goal_progress_ratio=0.2,
            dormant_score=0.7,
            tenure_days=120,
            last_deposit_amount=50.0,
            days_since_last_goal_activity=40,
        ),
        top_risk_factors=["No deposit in 35 days", "Irregular deposit pattern"],
        explanation="High risk.",
    )

    assert service.should_trigger_intervention(prediction, []) is True


def test_intervention_not_sent_if_cooldown_active() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="user-cooldown",
        risk_score=0.65,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.2,
            deposit_recency_days=35,
            deposit_trend=-0.5,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.3,
            streak_current=0,
            streak_longest=4,
            streak_strength=0.15,
            engagement_score=0.1,
            goal_progress_ratio=0.2,
            dormant_score=0.7,
            tenure_days=120,
            last_deposit_amount=50.0,
            days_since_last_goal_activity=40,
        ),
        top_risk_factors=[],
        explanation="High risk.",
    )

    recent = [
        InterventionRecord(
            intervention_id="int-1",
            user_id="user-cooldown",
            intervention_type="win_back",
            channel="push",
            sent_at=_now - timedelta(days=2),
            risk_score_at_send=0.6,
        ),
        InterventionRecord(
            intervention_id="int-2",
            user_id="user-cooldown",
            intervention_type="goal_nudge",
            channel="email",
            sent_at=_now - timedelta(days=3),
            risk_score_at_send=0.55,
        ),
    ]

    assert service.should_trigger_intervention(prediction, recent) is False


def test_critical_risk_always_allows_intervention() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="user-crit",
        risk_score=0.85,
        risk_level=ChurnRiskLevel.CRITICAL,
        features=ChurnFeatures(
            deposit_frequency_score=0.0,
            deposit_recency_days=90,
            deposit_trend=-1.0,
            average_deposit_amount=0.0,
            deposit_amount_cv=0.0,
            streak_current=0,
            streak_longest=0,
            streak_strength=0.0,
            engagement_score=0.0,
            goal_progress_ratio=0.0,
            dormant_score=1.0,
            tenure_days=180,
            last_deposit_amount=0.0,
            days_since_last_goal_activity=180,
        ),
        top_risk_factors=[],
        explanation="Critical.",
    )

    recent = [
        InterventionRecord(
            intervention_id=f"int-{i}",
            user_id="user-crit",
            intervention_type="win_back",
            channel="push",
            sent_at=_now - timedelta(days=i),
            risk_score_at_send=0.8,
        )
        for i in range(5)
    ]

    assert service.should_trigger_intervention(prediction, recent) is True


# ------------------------------------------------------------------
# Intervention type selection
# ------------------------------------------------------------------


def test_selects_streak_reminder_when_streak_active() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.6,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.3,
            deposit_recency_days=20,
            deposit_trend=-0.1,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=3,
            streak_longest=5,
            streak_strength=0.4,
            engagement_score=0.2,
            goal_progress_ratio=0.3,
            dormant_score=0.5,
            tenure_days=100,
            last_deposit_amount=80.0,
            days_since_last_goal_activity=15,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    assert service.select_intervention_type(prediction, []) == "streak_reminder"


def test_selects_goal_nudge_when_goal_progress_exists() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.6,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.3,
            deposit_recency_days=25,
            deposit_trend=-0.3,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=0,
            streak_longest=3,
            streak_strength=0.1,
            engagement_score=0.2,
            goal_progress_ratio=0.5,
            dormant_score=0.5,
            tenure_days=100,
            last_deposit_amount=80.0,
            days_since_last_goal_activity=20,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    assert service.select_intervention_type(prediction, []) == "goal_nudge"


def test_selects_win_back_for_highly_dormant_user() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.8,
        risk_level=ChurnRiskLevel.CRITICAL,
        features=ChurnFeatures(
            deposit_frequency_score=0.0,
            deposit_recency_days=80,
            deposit_trend=-0.8,
            average_deposit_amount=0.0,
            deposit_amount_cv=0.0,
            streak_current=0,
            streak_longest=0,
            streak_strength=0.0,
            engagement_score=0.0,
            goal_progress_ratio=0.0,
            dormant_score=0.9,
            tenure_days=180,
            last_deposit_amount=0.0,
            days_since_last_goal_activity=180,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    assert service.select_intervention_type(prediction, []) == "win_back"


def test_selects_deposit_celebration_when_no_other_options() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.6,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.3,
            deposit_recency_days=20,
            deposit_trend=-0.1,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=0,
            streak_longest=0,
            streak_strength=0.0,
            engagement_score=0.2,
            goal_progress_ratio=0.0,
            dormant_score=0.5,
            tenure_days=100,
            last_deposit_amount=80.0,
            days_since_last_goal_activity=15,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    assert service.select_intervention_type(prediction, []) == "deposit_celebration"


def test_selects_fallback_when_all_types_exhausted() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.6,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.3,
            deposit_recency_days=20,
            deposit_trend=-0.1,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=3,
            streak_longest=5,
            streak_strength=0.4,
            engagement_score=0.2,
            goal_progress_ratio=0.5,
            dormant_score=0.5,
            tenure_days=100,
            last_deposit_amount=80.0,
            days_since_last_goal_activity=15,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    all_types = ["streak_reminder", "goal_nudge", "win_back", "deposit_celebration"]
    recent = [
        InterventionRecord(
            intervention_id=f"int-{t}",
            user_id="u",
            intervention_type=t,
            channel="push",
            sent_at=_now - timedelta(days=1),
            risk_score_at_send=0.6,
        )
        for t in all_types
    ]

    assert service.select_intervention_type(prediction, recent) == "general_encouragement"


# ------------------------------------------------------------------
# LLM prompt generation
# ------------------------------------------------------------------


def test_build_intervention_prompt_contains_key_fields() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.7,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.2,
            deposit_recency_days=30,
            deposit_trend=-0.4,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=2,
            streak_longest=4,
            streak_strength=0.3,
            engagement_score=0.15,
            goal_progress_ratio=0.4,
            dormant_score=0.6,
            tenure_days=120,
            last_deposit_amount=60.0,
            days_since_last_goal_activity=25,
        ),
        top_risk_factors=["No deposit in 30 days"],
        explanation="High risk.",
    )

    prompt = service.build_intervention_prompt(prediction, "goal_nudge", user_name="Alex")

    assert "Alex" in prompt
    assert "high" in prompt.lower()
    assert "goal_nudge" in prompt
    assert "30" in prompt  # days since last deposit
    assert "Nester" in prompt


# ------------------------------------------------------------------
# Intervention text sanitisation
# ------------------------------------------------------------------


def test_generate_intervention_text_returns_llm_output() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.6,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.3,
            deposit_recency_days=20,
            deposit_trend=-0.1,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=0,
            streak_longest=3,
            streak_strength=0.1,
            engagement_score=0.2,
            goal_progress_ratio=0.3,
            dormant_score=0.5,
            tenure_days=100,
            last_deposit_amount=80.0,
            days_since_last_goal_activity=15,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    result = service.generate_intervention_text(prediction, "goal_nudge", "Hey there, keep going!")
    assert result == "Hey there, keep going!"


def test_generate_intervention_text_truncates_long_output() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.6,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.3,
            deposit_recency_days=20,
            deposit_trend=-0.1,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=0,
            streak_longest=3,
            streak_strength=0.1,
            engagement_score=0.2,
            goal_progress_ratio=0.3,
            dormant_score=0.5,
            tenure_days=100,
            last_deposit_amount=80.0,
            days_since_last_goal_activity=15,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    long_text = "word " * 200
    result = service.generate_intervention_text(prediction, "win_back", long_text)
    assert len(result) <= 500


def test_generate_intervention_text_uses_fallback_for_empty() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.6,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.3,
            deposit_recency_days=20,
            deposit_trend=-0.1,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=2,
            streak_longest=3,
            streak_strength=0.2,
            engagement_score=0.2,
            goal_progress_ratio=0.3,
            dormant_score=0.5,
            tenure_days=100,
            last_deposit_amount=80.0,
            days_since_last_goal_activity=15,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    result = service.generate_intervention_text(prediction, "streak_reminder", "")
    assert "streak" in result.lower()
    assert len(result) > 0


def test_fallback_intervention_streak_reminder() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.6,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.3,
            deposit_recency_days=20,
            deposit_trend=-0.1,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=5,
            streak_longest=8,
            streak_strength=0.5,
            engagement_score=0.2,
            goal_progress_ratio=0.3,
            dormant_score=0.5,
            tenure_days=100,
            last_deposit_amount=80.0,
            days_since_last_goal_activity=15,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    result = service._fallback_intervention(prediction, "streak_reminder")
    assert "5-week" in result


def test_fallback_intervention_goal_nudge() -> None:
    service = ChurnPredictionService()
    prediction = ChurnPrediction(
        user_id="u",
        risk_score=0.6,
        risk_level=ChurnRiskLevel.HIGH,
        features=ChurnFeatures(
            deposit_frequency_score=0.3,
            deposit_recency_days=20,
            deposit_trend=-0.1,
            average_deposit_amount=80.0,
            deposit_amount_cv=0.2,
            streak_current=0,
            streak_longest=3,
            streak_strength=0.1,
            engagement_score=0.2,
            goal_progress_ratio=0.45,
            dormant_score=0.5,
            tenure_days=100,
            last_deposit_amount=80.0,
            days_since_last_goal_activity=15,
        ),
        top_risk_factors=[],
        explanation=".",
    )

    result = service._fallback_intervention(prediction, "goal_nudge")
    assert "45%" in result
