from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.services.risk_profiling import (
    BehaviorEvent,
    BehaviorInput,
    QuestionnaireAnswer,
    RiskBand,
    RiskProfilingService,
    RiskProfile,
    QuestionnaireResult,
    RevealedPreference,
    _score_to_band,
)

_now = datetime(2026, 7, 27, tzinfo=timezone.utc)

_service = RiskProfilingService()


def _band(score: float) -> RiskBand:
    return _score_to_band(score)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _conservative_answers() -> list[QuestionnaireAnswer]:
    return [
        QuestionnaireAnswer(question_id="loss_reaction", option_id="lr_1"),
        QuestionnaireAnswer(question_id="time_horizon", option_id="th_1"),
        QuestionnaireAnswer(question_id="financial_cushion", option_id="fc_1"),
        QuestionnaireAnswer(question_id="risk_comfort", option_id="rc_1"),
    ]


def _aggressive_answers() -> list[QuestionnaireAnswer]:
    return [
        QuestionnaireAnswer(question_id="loss_reaction", option_id="lr_4"),
        QuestionnaireAnswer(question_id="time_horizon", option_id="th_4"),
        QuestionnaireAnswer(question_id="financial_cushion", option_id="fc_4"),
        QuestionnaireAnswer(question_id="risk_comfort", option_id="rc_4"),
    ]


def _moderate_answers() -> list[QuestionnaireAnswer]:
    return [
        QuestionnaireAnswer(question_id="loss_reaction", option_id="lr_2"),
        QuestionnaireAnswer(question_id="time_horizon", option_id="th_3"),
        QuestionnaireAnswer(question_id="financial_cushion", option_id="fc_3"),
        QuestionnaireAnswer(question_id="risk_comfort", option_id="rc_2"),
    ]


def _safe_vault_choices() -> list[BehaviorEvent]:
    return [
        BehaviorEvent(event_type="vault_choice", occurred_at=_now - timedelta(days=i), vault_risk_tier="low")
        for i in range(5)
    ]


def _risky_vault_choices() -> list[BehaviorEvent]:
    return [
        BehaviorEvent(event_type="vault_choice", occurred_at=_now - timedelta(days=i), vault_risk_tier="high")
        for i in range(5)
    ]


def _dip_snapshots() -> list[BehaviorEvent]:
    """Portfolio values showing a clear dip."""
    return [
        BehaviorEvent(event_type="portfolio_snapshot", occurred_at=_now - timedelta(days=10), amount=1000.0),
        BehaviorEvent(event_type="portfolio_snapshot", occurred_at=_now - timedelta(days=8), amount=850.0),
        BehaviorEvent(event_type="portfolio_snapshot", occurred_at=_now - timedelta(days=5), amount=950.0),
    ]


def _panic_withdrawals() -> list[BehaviorEvent]:
    """Withdrawals that coincide with the dip."""
    return [
        BehaviorEvent(event_type="withdrawal", occurred_at=_now - timedelta(days=8), amount=200.0),
    ]


def _hold_through_dips_no_withdrawals() -> list[BehaviorEvent]:
    """No withdrawals during dips."""
    return []


def _vault_moves_toward_safety() -> list[BehaviorEvent]:
    return [
        BehaviorEvent(
            event_type="vault_move",
            occurred_at=_now - timedelta(days=3),
            metadata={"from_risk_tier": "high", "to_risk_tier": "low"},
        ),
    ]


def _vault_moves_toward_risk() -> list[BehaviorEvent]:
    return [
        BehaviorEvent(
            event_type="vault_move",
            occurred_at=_now - timedelta(days=3),
            metadata={"from_risk_tier": "low", "to_risk_tier": "high"},
        ),
    ]


# ---------------------------------------------------------------------------
# Questionnaire scoring
# ---------------------------------------------------------------------------


def test_all_conervative_answers_produce_conservative_band() -> None:
    result = _service.score_questionnaire(_conservative_answers())

    assert result.stated_band == RiskBand.CONSERVATIVE
    assert result.stated_risk_score <= 33.0
    assert len(result.dimension_scores) == 4
    for dim_score in result.dimension_scores.values():
        assert dim_score <= 10.0


def test_all_aggressive_answers_produce_aggressive_band() -> None:
    result = _service.score_questionnaire(_aggressive_answers())

    assert result.stated_band == RiskBand.AGGRESSIVE
    assert result.stated_risk_score >= 67.0
    for dim_score in result.dimension_scores.values():
        assert dim_score >= 90.0


def test_moderate_answers_produce_moderate_band() -> None:
    result = _service.score_questionnaire(_moderate_answers())

    assert result.stated_band == RiskBand.MODERATE
    assert 33.0 < result.stated_risk_score < 67.0


def test_scoring_is_deterministic() -> None:
    answers = _moderate_answers()
    r1 = _service.score_questionnaire(answers)
    r2 = _service.score_questionnaire(answers)
    assert r1.stated_risk_score == r2.stated_risk_score
    assert r1.stated_band == r2.stated_band


def test_scoring_ignores_unknown_question_ids() -> None:
    answers = [
        QuestionnaireAnswer(question_id="nonexistent", option_id="xx"),
        QuestionnaireAnswer(question_id="loss_reaction", option_id="lr_3"),
    ]
    result = _service.score_questionnaire(answers)
    # Unknown question defaults to 50.0 for unmentioned dims; loss_reaction=60.0
    # score = 0.30*60 + 0.20*50 + 0.20*50 + 0.30*50 = 53.0
    assert result.stated_risk_score == 53.0


def test_scoring_ignores_unknown_option_ids() -> None:
    answers = [
        QuestionnaireAnswer(question_id="loss_reaction", option_id="nonexistent"),
    ]
    result = _service.score_questionnaire(answers)
    assert result.raw_score == 50.0


def test_mixed_answers_produce_intermediate_score() -> None:
    answers = [
        QuestionnaireAnswer(question_id="loss_reaction", option_id="lr_1"),
        QuestionnaireAnswer(question_id="time_horizon", option_id="th_4"),
        QuestionnaireAnswer(question_id="financial_cushion", option_id="fc_1"),
        QuestionnaireAnswer(question_id="risk_comfort", option_id="rc_4"),
    ]
    result = _service.score_questionnaire(answers)
    assert 33.0 < result.stated_risk_score < 67.0


# ---------------------------------------------------------------------------
# Revealed-preference inference
# ---------------------------------------------------------------------------


def test_safe_vault_choices_infer_conservative() -> None:
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=_safe_vault_choices(),
        deposit_events=[],
        withdrawal_events=[],
        vault_moves=[],
        portfolio_value_snapshots=[],
    )
    revealed = _service.infer_revealed_preference(behavior)
    assert revealed.revealed_score <= 30.0
    assert revealed.confidence > 0.0
    assert "vault_choice" in revealed.signals


def test_risky_vault_choices_infer_aggressive() -> None:
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=_risky_vault_choices(),
        deposit_events=[],
        withdrawal_events=[],
        vault_moves=[],
        portfolio_value_snapshots=[],
    )
    revealed = _service.infer_revealed_preference(behavior)
    assert revealed.revealed_score >= 70.0
    assert "vault_choice" in revealed.signals


def test_panic_withdrawal_during_dip_infers_conservative() -> None:
    """Acceptance criterion: a panic seller is inferred conservative."""
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=[],
        deposit_events=[],
        withdrawal_events=_panic_withdrawals(),
        vault_moves=[],
        portfolio_value_snapshots=_dip_snapshots(),
    )
    revealed = _service.infer_revealed_preference(behavior)

    assert revealed.revealed_score <= 40.0
    assert "withdrawal_on_dip" in revealed.signals
    assert revealed.signals["withdrawal_on_dip"] < 50.0


def test_hold_through_dip_infers_aggressive() -> None:
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=[],
        deposit_events=[],
        withdrawal_events=_hold_through_dips_no_withdrawals(),
        vault_moves=[],
        portfolio_value_snapshots=_dip_snapshots(),
    )
    revealed = _service.infer_revealed_preference(behavior)

    assert revealed.revealed_score >= 60.0
    assert "hold_through_volatility" in revealed.signals


def test_vault_moves_toward_safety_signal_conservative() -> None:
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=[],
        deposit_events=[],
        withdrawal_events=[],
        vault_moves=_vault_moves_toward_safety(),
        portfolio_value_snapshots=[],
    )
    revealed = _service.infer_revealed_preference(behavior)
    assert revealed.signals["vault_move_direction"] <= 30.0


def test_vault_moves_toward_risk_signal_aggressive() -> None:
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=[],
        deposit_events=[],
        withdrawal_events=[],
        vault_moves=_vault_moves_toward_risk(),
        portfolio_value_snapshots=[],
    )
    revealed = _service.infer_revealed_preference(behavior)
    assert revealed.signals["vault_move_direction"] >= 70.0


def test_no_behavioural_data_returns_neutral_with_zero_confidence() -> None:
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=[],
        deposit_events=[],
        withdrawal_events=[],
        vault_moves=[],
        portfolio_value_snapshots=[],
    )
    revealed = _service.infer_revealed_preference(behavior)
    assert revealed.revealed_score == 50.0
    assert revealed.confidence == 0.0
    assert revealed.signal_count == 0


def test_multiple_signals_increase_confidence() -> None:
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=_risky_vault_choices(),
        deposit_events=[],
        withdrawal_events=_panic_withdrawals(),
        vault_moves=_vault_moves_toward_risk(),
        portfolio_value_snapshots=_dip_snapshots(),
    )
    revealed = _service.infer_revealed_preference(behavior)
    assert revealed.signal_count == 4
    assert revealed.confidence == 1.0


def test_revealed_inference_is_deterministic() -> None:
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=_risky_vault_choices(),
        deposit_events=[],
        withdrawal_events=[],
        vault_moves=[],
        portfolio_value_snapshots=[],
    )
    r1 = _service.infer_revealed_preference(behavior)
    r2 = _service.infer_revealed_preference(behavior)
    assert r1.revealed_score == r2.revealed_score
    assert r1.confidence == r2.confidence


# ---------------------------------------------------------------------------
# Stated/revealed reconciliation
# ---------------------------------------------------------------------------


def test_reconciliation_combines_stated_and_revealed() -> None:
    stated = _service.score_questionnaire(_moderate_answers())
    revealed = RevealedPreference(
        revealed_score=60.0,
        revealed_band=_band(60.0),
        confidence=0.3,
        signal_count=1,
        signals={"vault_choice": 60.0},
        reasoning="Moderate vault choices.",
    )
    profile = _service.reconcile("user-1", stated, revealed)

    assert profile.user_id == "user-1"
    assert 0.0 <= profile.risk_score <= 100.0
    assert profile.risk_band in (RiskBand.CONSERVATIVE, RiskBand.MODERATE, RiskBand.AGGRESSIVE)
    assert profile.version == 1
    assert profile.stated_score == stated.stated_risk_score
    assert profile.revealed_score == 60.0


def test_low_confidence_gives_stated_more_weight() -> None:
    stated = _service.score_questionnaire(_aggressive_answers())
    revealed_low = RevealedPreference(
        revealed_score=10.0,
        revealed_band=_band(10.0),
        confidence=0.2,
        signal_count=1,
        signals={"vault_choice": 10.0},
        reasoning="Safe vaults.",
    )
    profile = _service.reconcile("u", stated, revealed_low)

    # With low confidence: 55% stated (100) + 45% revealed (10) = 59.5
    assert 55.0 <= profile.risk_score <= 65.0


def test_high_confidence_gives_revealed_more_weight() -> None:
    stated = _service.score_questionnaire(_aggressive_answers())
    revealed_high = RevealedPreference(
        revealed_score=10.0,
        revealed_band=_band(10.0),
        confidence=0.7,
        signal_count=3,
        signals={"vault_choice": 10.0, "hold": 10.0, "dip": 10.0},
        reasoning="Very conservative behaviour.",
    )
    profile = _service.reconcile("u", stated, revealed_high)

    # With high confidence: 35% stated (100) + 65% revealed (10) = 41.5
    assert 35.0 <= profile.risk_score <= 50.0


def test_divergence_detected_when_gap_exceeds_20_points() -> None:
    stated = _service.score_questionnaire(_aggressive_answers())
    revealed = RevealedPreference(
        revealed_score=10.0,
        revealed_band=_band(10.0),
        confidence=0.8,
        signal_count=3,
        signals={},
        reasoning="Conservative.",
    )
    profile = _service.reconcile("u", stated, revealed)
    assert profile.divergence_detected is True


def test_no_divergence_when_scores_are_close() -> None:
    stated = _service.score_questionnaire(_moderate_answers())
    revealed = RevealedPreference(
        revealed_score=stated.stated_risk_score - 5.0,
        revealed_band=_band(stated.stated_risk_score - 5.0),
        confidence=0.5,
        signal_count=2,
        signals={},
        reasoning="Aligned.",
    )
    profile = _service.reconcile("u", stated, revealed)
    assert profile.divergence_detected is False


def test_reconciliation_increments_version() -> None:
    stated = _service.score_questionnaire(_moderate_answers())
    revealed = RevealedPreference(
        revealed_score=50.0,
        revealed_band=_band(50.0),
        confidence=0.3,
        signal_count=1,
        signals={},
        reasoning=".",
    )
    p1 = _service.reconcile("u", stated, revealed)
    p2 = _service.reconcile("u", stated, revealed, previous_profile=p1)
    assert p2.version == 2


# ---------------------------------------------------------------------------
# Acceptance criterion: panic seller test
# ---------------------------------------------------------------------------


def test_panic_seller_inferred_conservative_despite_aggressive_answers() -> None:
    """Core acceptance criterion: behaviour overrides stated preference."""
    stated = _service.score_questionnaire(_aggressive_answers())
    assert stated.stated_band == RiskBand.AGGRESSIVE

    behavior = BehaviorInput(
        user_id="u",
        vault_choices=[BehaviorEvent(event_type="vault_choice", occurred_at=_now, vault_risk_tier="low")],
        deposit_events=[],
        withdrawal_events=_panic_withdrawals(),
        vault_moves=[BehaviorEvent(
            event_type="vault_move",
            occurred_at=_now - timedelta(days=1),
            metadata={"from_risk_tier": "high", "to_risk_tier": "low"},
        )],
        portfolio_value_snapshots=_dip_snapshots(),
    )
    revealed = _service.infer_revealed_preference(behavior)

    profile = _service.reconcile("u", stated, revealed)

    assert revealed.revealed_score < 40.0
    assert profile.risk_band in (RiskBand.CONSERVATIVE, RiskBand.MODERATE)
    assert profile.divergence_detected is True


# ---------------------------------------------------------------------------
# Profile as optimizer input
# ---------------------------------------------------------------------------


def test_profile_has_all_optimizer_required_fields() -> None:
    stated = _service.score_questionnaire(_moderate_answers())
    revealed = RevealedPreference(
        revealed_score=55.0,
        revealed_band=_band(55.0),
        confidence=0.6,
        signal_count=2,
        signals={},
        reasoning=".",
    )
    profile = _service.reconcile("u", stated, revealed)

    assert hasattr(profile, "risk_score")
    assert hasattr(profile, "risk_band")
    assert hasattr(profile, "stated_score")
    assert hasattr(profile, "revealed_score")
    assert hasattr(profile, "explanation")
    assert 0.0 <= profile.risk_score <= 100.0


def test_optimizer_band_matches_score() -> None:
    stated = _service.score_questionnaire(_conservative_answers())
    revealed = RevealedPreference(
        revealed_score=20.0,
        revealed_band=_band(20.0),
        confidence=0.5,
        signal_count=2,
        signals={},
        reasoning=".",
    )
    profile = _service.reconcile("u", stated, revealed)
    assert profile.risk_band == _score_to_band(profile.risk_score)


# ---------------------------------------------------------------------------
# Re-evaluation
# ---------------------------------------------------------------------------


def test_reevaluation_updates_profile_and_retains_history() -> None:
    stated = _service.score_questionnaire(_aggressive_answers())
    revealed_initial = RevealedPreference(
        revealed_score=80.0,
        revealed_band=_band(80.0),
        confidence=0.3,
        signal_count=1,
        signals={"vault_choice": 80.0},
        reasoning="Aggressive vaults.",
    )
    profile_v1 = _service.reconcile("u", stated, revealed_initial)
    assert profile_v1.version == 1

    # After more data, behaviour reveals conservative tendency
    revealed_new = RevealedPreference(
        revealed_score=20.0,
        revealed_band=_band(20.0),
        confidence=0.8,
        signal_count=3,
        signals={"vault_choice": 20.0, "hold": 20.0, "dip": 20.0},
        reasoning="Conservative behaviour.",
    )
    profile_v2 = _service.reconcile("u", stated, revealed_new, previous_profile=profile_v1)

    assert profile_v2.version == 2
    assert profile_v2.risk_score < profile_v1.risk_score
    assert profile_v2.revealed_score == 20.0


def test_reevaluation_with_full_behaviour_shift() -> None:
    stated = _service.score_questionnaire(_conservative_answers())
    revealed_old = RevealedPreference(
        revealed_score=15.0,
        revealed_band=_band(15.0),
        confidence=0.8,
        signal_count=3,
        signals={},
        reasoning=".",
    )
    p1 = _service.reconcile("u", stated, revealed_old)
    assert p1.risk_band == RiskBand.CONSERVATIVE

    revealed_new = RevealedPreference(
        revealed_score=85.0,
        revealed_band=_band(85.0),
        confidence=0.8,
        signal_count=3,
        signals={},
        reasoning=".",
    )
    p2 = _service.reconcile("u", stated, revealed_new, previous_profile=p1)

    assert p2.version == 2
    assert p2.revealed_score == 85.0
    assert p2.risk_band != RiskBand.CONSERVATIVE or p2.risk_score > p1.risk_score


# ---------------------------------------------------------------------------
# Explanation
# ---------------------------------------------------------------------------


def test_explanation_mentions_stated_and_revealed() -> None:
    stated = _service.score_questionnaire(_moderate_answers())
    revealed = RevealedPreference(
        revealed_score=55.0,
        revealed_band=_band(55.0),
        confidence=0.5,
        signal_count=2,
        signals={"vault_choice": 55.0},
        reasoning=".",
    )
    profile = _service.reconcile("u", stated, revealed)
    assert "stated" in profile.explanation.lower() or "questionnaire" in profile.explanation.lower()
    assert "behaviour" in profile.explanation.lower() or "behavioural" in profile.explanation.lower()


def test_explanation_notes_divergence() -> None:
    stated = _service.score_questionnaire(_aggressive_answers())
    revealed = RevealedPreference(
        revealed_score=5.0,
        revealed_band=_band(5.0),
        confidence=0.9,
        signal_count=3,
        signals={},
        reasoning=".",
    )
    profile = _service.reconcile("u", stated, revealed)
    assert profile.divergence_detected
    assert "diverge" in profile.explanation.lower() or "divergence" in profile.explanation.lower()


# ---------------------------------------------------------------------------
# LLM prompt
# ---------------------------------------------------------------------------


def test_llm_prompt_contains_profile_data() -> None:
    stated = _service.score_questionnaire(_moderate_answers())
    revealed = RevealedPreference(
        revealed_score=55.0,
        revealed_band=_band(55.0),
        confidence=0.6,
        signal_count=2,
        signals={},
        reasoning=".",
    )
    profile = _service.reconcile("u", stated, revealed)
    prompt = _service.build_llm_explanation_prompt(profile)

    assert "Nester" in prompt
    assert profile.risk_band.value in prompt
    assert "Do NOT" in prompt
    assert "upsell" in prompt.lower()


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_empty_questionnaire_returns_default_score() -> None:
    result = _service.score_questionnaire([])
    assert result.stated_risk_score == 50.0
    assert result.stated_band == RiskBand.MODERATE


def test_score_to_band_boundaries() -> None:
    assert _score_to_band(0.0) == RiskBand.CONSERVATIVE
    assert _score_to_band(33.0) == RiskBand.CONSERVATIVE
    assert _score_to_band(33.1) == RiskBand.MODERATE
    assert _score_to_band(66.0) == RiskBand.MODERATE
    assert _score_to_band(66.1) == RiskBand.AGGRESSIVE
    assert _score_to_band(100.0) == RiskBand.AGGRESSIVE


def test_revealed_preference_clamps_to_bounds() -> None:
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=[
            BehaviorEvent(event_type="vault_choice", occurred_at=_now, vault_risk_tier="high")
            for _ in range(10)
        ],
        deposit_events=[],
        withdrawal_events=[],
        vault_moves=[BehaviorEvent(
            event_type="vault_move",
            occurred_at=_now,
            metadata={"from_risk_tier": "low", "to_risk_tier": "high"},
        ) for _ in range(10)],
        portfolio_value_snapshots=[],
    )
    revealed = _service.infer_revealed_preference(behavior)
    assert 0.0 <= revealed.revealed_score <= 100.0


def test_reconciliation_clamps_to_bounds() -> None:
    stated = _service.score_questionnaire(_aggressive_answers())
    revealed = RevealedPreference(
        revealed_score=100.0,
        revealed_band=_band(100.0),
        confidence=1.0,
        signal_count=4,
        signals={},
        reasoning=".",
    )
    profile = _service.reconcile("u", stated, revealed)
    assert 0.0 <= profile.risk_score <= 100.0


def test_mixed_vault_choices_produce_moderate_signal() -> None:
    mixed = [
        BehaviorEvent(event_type="vault_choice", occurred_at=_now - timedelta(days=0), vault_risk_tier="low"),
        BehaviorEvent(event_type="vault_choice", occurred_at=_now - timedelta(days=1), vault_risk_tier="high"),
        BehaviorEvent(event_type="vault_choice", occurred_at=_now - timedelta(days=2), vault_risk_tier="medium"),
    ]
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=mixed,
        deposit_events=[],
        withdrawal_events=[],
        vault_moves=[],
        portfolio_value_snapshots=[],
    )
    revealed = _service.infer_revealed_preference(behavior)
    assert 40.0 <= revealed.revealed_score <= 60.0


def test_no_dips_in_snapshots_returns_neutral_hold_signal() -> None:
    snapshots = [
        BehaviorEvent(event_type="snapshot", occurred_at=_now - timedelta(days=5), amount=100.0),
        BehaviorEvent(event_type="snapshot", occurred_at=_now - timedelta(days=3), amount=110.0),
        BehaviorEvent(event_type="snapshot", occurred_at=_now - timedelta(days=1), amount=105.0),
    ]
    behavior = BehaviorInput(
        user_id="u",
        vault_choices=[],
        deposit_events=[],
        withdrawal_events=[],
        vault_moves=[],
        portfolio_value_snapshots=snapshots,
    )
    revealed = _service.infer_revealed_preference(behavior)
    assert revealed.signals.get("hold_through_volatility") == 50.0
