from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any


# ---------------------------------------------------------------------------
# Risk bands
# ---------------------------------------------------------------------------


class RiskBand(str, Enum):
    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    AGGRESSIVE = "aggressive"


# ---------------------------------------------------------------------------
# Questionnaire
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class RiskQuestion:
    """A single risk-profiling question with weighted scoring."""

    question_id: str
    text: str
    dimension: str
    options: list[RiskOption]


@dataclass(slots=True)
class RiskOption:
    """An answer option for a risk-profiling question."""

    option_id: str
    label: str
    score: float
    explanation: str


@dataclass(slots=True)
class QuestionnaireAnswer:
    """A user's answer to a single question."""

    question_id: str
    option_id: str


@dataclass(slots=True)
class QuestionnaireResult:
    """Aggregated result from the stated-preference questionnaire."""

    answers: list[QuestionnaireAnswer]
    raw_score: float
    dimension_scores: dict[str, float]
    stated_risk_score: float
    stated_band: RiskBand


# ---------------------------------------------------------------------------
# Revealed-preference inference
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class BehaviorEvent:
    """A behavioral signal used for revealed-preference inference."""

    event_type: str
    occurred_at: datetime
    amount: float = 0.0
    vault_risk_tier: str = "unknown"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class BehaviorInput:
    """Behavioral signals available for a single user."""

    user_id: str
    vault_choices: list[BehaviorEvent]
    deposit_events: list[BehaviorEvent]
    withdrawal_events: list[BehaviorEvent]
    vault_moves: list[BehaviorEvent]
    portfolio_value_snapshots: list[BehaviorEvent]


@dataclass(slots=True)
class RevealedPreference:
    """Inferred risk preference from actual behavior."""

    revealed_score: float
    revealed_band: RiskBand
    confidence: float
    signal_count: int
    signals: dict[str, float]
    reasoning: str


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class RiskProfile:
    """Authoritative risk-tolerance profile for a user."""

    user_id: str
    risk_score: float
    risk_band: RiskBand
    stated_score: float
    stated_band: RiskBand
    revealed_score: float
    revealed_band: RiskBand
    revealed_confidence: float
    divergence_detected: bool
    explanation: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    version: int = 1


@dataclass(slots=True)
class RiskProfileSnapshot:
    """Historical snapshot of a risk profile for audit trail."""

    snapshot_id: str
    user_id: str
    risk_score: float
    risk_band: RiskBand
    version: int
    recorded_at: datetime
    reason: str


# ---------------------------------------------------------------------------
# Dimension weights for the questionnaire
# ---------------------------------------------------------------------------

_DIMENSION_WEIGHTS: dict[str, float] = {
    "loss_reaction": 0.30,
    "time_horizon": 0.20,
    "financial_cushion": 0.20,
    "risk_comfort": 0.30,
}

# Reconciliation weights — revealed behaviour is weighted more heavily
# once enough data exists (confidence >= threshold).
_STATED_BASE_WEIGHT = 0.55
_REVEALED_BASE_WEIGHT = 0.45
_STATED_MATURED_WEIGHT = 0.35
_REVEALED_MATURED_WEIGHT = 0.65
_MATURED_CONFIDENCE_THRESHOLD = 0.5

# Band thresholds (inclusive upper bounds)
_CONSERVATIVE_CEILING = 33.0
_MODERATE_CEILING = 66.0


def _score_to_band(score: float) -> RiskBand:
    if score <= _CONSERVATIVE_CEILING:
        return RiskBand.CONSERVATIVE
    if score <= _MODERATE_CEILING:
        return RiskBand.MODERATE
    return RiskBand.AGGRESSIVE


# ---------------------------------------------------------------------------
# Questionnaire definition
# ---------------------------------------------------------------------------

_QUESTIONS: list[RiskQuestion] = [
    RiskQuestion(
        question_id="loss_reaction",
        text="If the value of your savings dropped 10% in a single month, how would you react?",
        dimension="loss_reaction",
        options=[
            RiskOption("lr_1", "I would move everything to the safest option immediately", 0.0,
                       "Immediate flight to safety indicates low loss tolerance."),
            RiskOption("lr_2", "I would be worried and consider reducing my exposure", 25.0,
                       "Moderate worry suggests partial loss tolerance."),
            RiskOption("lr_3", "I would hold steady and wait for recovery", 60.0,
                       "Holding through a dip shows meaningful risk tolerance."),
            RiskOption("lr_4", "I would see it as a buying opportunity and add more", 100.0,
                       "Buying dips indicates high risk tolerance."),
        ],
    ),
    RiskQuestion(
        question_id="time_horizon",
        text="When do you expect to need the money you are saving?",
        dimension="time_horizon",
        options=[
            RiskOption("th_1", "Within the next 6 months", 10.0,
                       "Short horizon limits ability to recover from losses."),
            RiskOption("th_2", "In 6 to 18 months", 35.0,
                       "Medium-short horizon allows some recovery time."),
            RiskOption("th_3", "In 1 to 3 years", 65.0,
                       "Medium-long horizon provides meaningful recovery runway."),
            RiskOption("th_4", "Not for 3+ years", 100.0,
                       "Long horizon maximises recovery time and risk capacity."),
        ],
    ),
    RiskQuestion(
        question_id="financial_cushion",
        text="Do you have an emergency fund or other savings that cover at least 3 months of expenses?",
        dimension="financial_cushion",
        options=[
            RiskOption("fc_1", "No, I do not have any emergency savings", 0.0,
                       "No cushion means any loss directly impacts living expenses."),
            RiskOption("fc_2", "I have about 1 month of expenses saved", 30.0,
                       "Minimal cushion provides limited buffer."),
            RiskOption("fc_3", "I have 3 to 6 months saved", 70.0,
                       "Solid cushion absorbs short-term losses without lifestyle impact."),
            RiskOption("fc_4", "I have more than 6 months saved", 100.0,
                       "Strong cushion fully decouples savings risk from daily life."),
        ],
    ),
    RiskQuestion(
        question_id="risk_comfort",
        text="Would you accept a lower return if it meant your savings were safer?",
        dimension="risk_comfort",
        options=[
            RiskOption("rc_1", "Yes, safety is my top priority", 0.0,
                       "Strong safety preference indicates conservative orientation."),
            RiskOption("rc_2", "I would prefer a balance between safety and returns", 40.0,
                       "Balanced preference maps to moderate risk tolerance."),
            RiskOption("rc_3", "I would take more risk for meaningfully higher returns", 75.0,
                       "Return-seeking behaviour indicates above-average risk tolerance."),
            RiskOption("rc_4", "I would maximise returns and accept the volatility", 100.0,
                       "Return maximisation indicates aggressive risk orientation."),
        ],
    ),
]


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class RiskProfilingService:
    """Determine a user's risk tolerance from stated preferences and behaviour.

    This service is intentionally deterministic: the risk score is a
    documented, reproducible function of inputs.  LLM calls are limited
    to *explaining* the profile in natural language — they never influence
    the score itself.

    The profiling serves matching and duty-of-care: ensuring conservative
    users are steered away from volatile products and aggressive users
    are not held back.  It is never used as an upsell funnel.
    """

    def __init__(self) -> None:
        self._questions = {q.question_id: q for q in _QUESTIONS}

    # ------------------------------------------------------------------
    # Public API — questionnaire
    # ------------------------------------------------------------------

    def get_questions(self) -> list[RiskQuestion]:
        return list(_QUESTIONS)

    def score_questionnaire(self, answers: list[QuestionnaireAnswer]) -> QuestionnaireResult:
        """Score the stated-preference questionnaire deterministically."""
        dimension_scores: dict[str, list[float]] = {d: [] for d in _DIMENSION_WEIGHTS}

        for answer in answers:
            question = self._questions.get(answer.question_id)
            if question is None:
                continue
            option = next((o for o in question.options if o.option_id == answer.option_id), None)
            if option is None:
                continue
            dimension_scores[question.dimension].append(option.score)

        avg_by_dimension: dict[str, float] = {}
        for dim, scores in dimension_scores.items():
            avg_by_dimension[dim] = sum(scores) / len(scores) if scores else 50.0

        raw_score = sum(
            avg_by_dimension.get(dim, 50.0) * weight
            for dim, weight in _DIMENSION_WEIGHTS.items()
        )
        raw_score = max(0.0, min(100.0, raw_score))

        return QuestionnaireResult(
            answers=answers,
            raw_score=round(raw_score, 2),
            dimension_scores={k: round(v, 2) for k, v in avg_by_dimension.items()},
            stated_risk_score=round(raw_score, 2),
            stated_band=_score_to_band(raw_score),
        )

    # ------------------------------------------------------------------
    # Public API — revealed preference
    # ------------------------------------------------------------------

    def infer_revealed_preference(self, behavior: BehaviorInput) -> RevealedPreference:
        """Infer risk tolerance from actual saving/investing behaviour."""
        signals: dict[str, float] = {}
        signal_count = 0

        vault_signal = self._vault_choice_signal(behavior)
        if vault_signal is not None:
            signals["vault_choice"] = vault_signal
            signal_count += 1

        hold_signal = self._hold_through_volatility_signal(behavior)
        if hold_signal is not None:
            signals["hold_through_volatility"] = hold_signal
            signal_count += 1

        dip_signal = self._withdrawal_on_dip_signal(behavior)
        if dip_signal is not None:
            signals["withdrawal_on_dip"] = dip_signal
            signal_count += 1

        move_signal = self._vault_move_signal(behavior)
        if move_signal is not None:
            signals["vault_move_direction"] = move_signal
            signal_count += 1

        if signal_count == 0:
            return RevealedPreference(
                revealed_score=50.0,
                revealed_band=RiskBand.MODERATE,
                confidence=0.0,
                signal_count=0,
                signals={},
                reasoning="Insufficient behavioural data to infer risk preference.",
            )

        weights = {
            "vault_choice": 0.30,
            "hold_through_volatility": 0.25,
            "withdrawal_on_dip": 0.25,
            "vault_move_direction": 0.20,
        }
        total_weight = sum(weights.get(k, 0.0) for k in signals)
        weighted_sum = sum(signals[k] * weights.get(k, 0.0) for k in signals)
        score = weighted_sum / total_weight if total_weight > 0 else 50.0
        score = max(0.0, min(100.0, score))

        confidence = min(1.0, signal_count / 3.0)

        reasoning_parts: list[str] = []
        if "vault_choice" in signals:
            reasoning_parts.append(self._describe_vault_choice(signals["vault_choice"]))
        if "hold_through_volatility" in signals:
            reasoning_parts.append(self._describe_hold(signals["hold_through_volatility"]))
        if "withdrawal_on_dip" in signals:
            reasoning_parts.append(self._describe_dip_withdrawal(signals["withdrawal_on_dip"]))
        if "vault_move_direction" in signals:
            reasoning_parts.append(self._describe_move(signals["vault_move_direction"]))

        return RevealedPreference(
            revealed_score=round(score, 2),
            revealed_band=_score_to_band(score),
            confidence=round(confidence, 2),
            signal_count=signal_count,
            signals={k: round(v, 2) for k, v in signals.items()},
            reasoning=" ".join(reasoning_parts) if reasoning_parts else "No clear signal.",
        )

    # ------------------------------------------------------------------
    # Public API — reconciliation
    # ------------------------------------------------------------------

    def reconcile(
        self,
        user_id: str,
        stated: QuestionnaireResult,
        revealed: RevealedPreference,
        previous_profile: RiskProfile | None = None,
    ) -> RiskProfile:
        """Combine stated and revealed preferences into an authoritative profile.

        Over time, as revealed-confidence grows, behaviour is weighted more
        heavily than stated answers — because what people *do* is a more
        reliable signal than what they *say*.
        """
        if revealed.confidence >= _MATURED_CONFIDENCE_THRESHOLD:
            w_stated = _STATED_MATURED_WEIGHT
            w_revealed = _REVEALED_MATURED_WEIGHT
        else:
            w_stated = _STATED_BASE_WEIGHT
            w_revealed = _REVEALED_BASE_WEIGHT

        combined = (w_stated * stated.stated_risk_score) + (w_revealed * revealed.revealed_score)
        combined = max(0.0, min(100.0, combined))

        divergence = abs(stated.stated_risk_score - revealed.revealed_score) > 20.0
        version = (previous_profile.version + 1) if previous_profile else 1

        explanation = self._build_explanation(
            stated=stated,
            revealed=revealed,
            combined_score=combined,
            divergence=divergence,
            w_stated=w_stated,
            w_revealed=w_revealed,
        )

        return RiskProfile(
            user_id=user_id,
            risk_score=round(combined, 2),
            risk_band=_score_to_band(combined),
            stated_score=stated.stated_risk_score,
            stated_band=stated.stated_band,
            revealed_score=revealed.revealed_score,
            revealed_band=_score_to_band(revealed.revealed_score),
            revealed_confidence=revealed.confidence,
            divergence_detected=divergence,
            explanation=explanation,
            version=version,
        )

    def build_llm_explanation_prompt(self, profile: RiskProfile) -> str:
        """Build a prompt for the LLM to explain the profile in natural language.

        The LLM is used only for natural-language delivery, never for scoring.
        """
        return (
            "You are a friendly savings coach for Nester, a savings platform.\n"
            "Explain the user's risk-tolerance profile in 2-3 short sentences.\n\n"
            f"Risk score: {profile.risk_score}/100\n"
            f"Risk band: {profile.risk_band.value}\n"
            f"Stated score (questionnaire): {profile.stated_score}/100 ({profile.stated_band.value})\n"
            f"Inferred from behaviour: {profile.revealed_score}/100 ({profile.revealed_band.value})\n"
            f"Behavioural confidence: {profile.revealed_confidence:.0%}\n"
            f"Divergence detected: {'Yes' if profile.divergence_detected else 'No'}\n"
            f"Reasoning: {profile.explanation}\n\n"
            "Rules:\n"
            "- Be warm and supportive, not clinical.\n"
            "- If stated and revealed diverge, acknowledge the user said one thing but "
            "their behaviour suggests another, gently.\n"
            "- Mention the risk band in plain language.\n"
            "- Do NOT mention scores or percentages.\n"
            "- Do NOT upsell riskier products.\n"
        )

    # ------------------------------------------------------------------
    # Behavioural signal extraction
    # ------------------------------------------------------------------

    def _vault_choice_signal(self, behavior: BehaviorInput) -> float | None:
        """Score vault choices: higher-risk vault selection = more aggressive."""
        if not behavior.vault_choices:
            return None
        risk_map = {"low": 20.0, "medium": 55.0, "high": 90.0, "unknown": 50.0}
        scores = [risk_map.get(v.vault_risk_tier, 50.0) for v in behavior.vault_choices]
        return sum(scores) / len(scores)

    def _hold_through_volatility_signal(self, behavior: BehaviorInput) -> float | None:
        """Score whether the user holds through portfolio dips."""
        if len(behavior.portfolio_value_snapshots) < 2:
            return None

        sorted_snapshots = sorted(behavior.portfolio_value_snapshots, key=lambda e: e.occurred_at)
        dips_held = 0
        total_dips = 0

        for i in range(1, len(sorted_snapshots)):
            prev_val = sorted_snapshots[i - 1].amount
            curr_val = sorted_snapshots[i].amount
            if prev_val > 0 and curr_val < prev_val * 0.95:
                total_dips += 1
                has_withdrawal = any(
                    w.occurred_at > sorted_snapshots[i - 1].occurred_at
                    and w.occurred_at <= sorted_snapshots[i].occurred_at
                    for w in behavior.withdrawal_events
                )
                if not has_withdrawal:
                    dips_held += 1

        if total_dips == 0:
            return 50.0

        hold_ratio = dips_held / total_dips
        return hold_ratio * 100.0

    def _withdrawal_on_dip_signal(self, behavior: BehaviorInput) -> float | None:
        """Score withdrawals that coincide with portfolio dips."""
        if not behavior.withdrawal_events or len(behavior.portfolio_value_snapshots) < 2:
            return None

        sorted_snapshots = sorted(behavior.portfolio_value_snapshots, key=lambda e: e.occurred_at)
        dip_windows = []
        for i in range(1, len(sorted_snapshots)):
            prev_val = sorted_snapshots[i - 1].amount
            curr_val = sorted_snapshots[i].amount
            if prev_val > 0 and curr_val < prev_val * 0.95:
                dip_windows.append((sorted_snapshots[i - 1].occurred_at, sorted_snapshots[i].occurred_at))

        if not dip_windows:
            return 50.0

        panic_withdrawals = 0
        for withdrawal in behavior.withdrawal_events:
            for window_start, window_end in dip_windows:
                if window_start <= withdrawal.occurred_at <= window_end:
                    panic_withdrawals += 1
                    break

        panic_ratio = panic_withdrawals / max(len(behavior.withdrawal_events), 1)
        return max(0.0, (1.0 - panic_ratio) * 100.0)

    def _vault_move_signal(self, behavior: BehaviorInput) -> float | None:
        """Score direction of vault moves: toward safety vs. toward yield."""
        if not behavior.vault_moves:
            return None

        risk_map = {"low": 20.0, "medium": 55.0, "high": 90.0, "unknown": 50.0}
        moves_toward_risk = 0
        moves_toward_safety = 0

        for move in behavior.vault_moves:
            from_tier = move.metadata.get("from_risk_tier", "unknown")
            to_tier = move.metadata.get("to_risk_tier", "unknown")
            from_score = risk_map.get(from_tier, 50.0)
            to_score = risk_map.get(to_tier, 50.0)

            if to_score > from_score + 10:
                moves_toward_risk += 1
            elif from_score > to_score + 10:
                moves_toward_safety += 1

        total_directional = moves_toward_risk + moves_toward_safety
        if total_directional == 0:
            return 50.0

        return (moves_toward_risk / total_directional) * 100.0

    # ------------------------------------------------------------------
    # Explanation building
    # ------------------------------------------------------------------

    def _build_explanation(
        self,
        stated: QuestionnaireResult,
        revealed: RevealedPreference,
        combined_score: float,
        divergence: bool,
        w_stated: float,
        w_revealed: float,
    ) -> str:
        parts: list[str] = []

        parts.append(
            f"Stated risk tolerance is {stated.stated_band.value} "
            f"(score {stated.stated_risk_score}/100) based on a {len(stated.answers)}-question assessment."
        )

        if revealed.confidence > 0:
            parts.append(
                f"Behavioural analysis infers {revealed.revealed_band.value} risk tolerance "
                f"(score {revealed.revealed_score}/100) from {revealed.signal_count} signal(s), "
                f"with {revealed.confidence:.0%} confidence."
            )
        else:
            parts.append("No behavioural data available yet; profile relies on stated preferences.")

        if divergence:
            parts.append(
                "Stated and revealed preferences diverge by more than 20 points. "
                "Behavioural signals are given greater weight as they reflect actual choices."
            )

        parts.append(
            f"Combined score: {combined_score:.1f}/100 "
            f"(stated weight {w_stated:.0%}, revealed weight {w_revealed:.0%})."
        )

        return " ".join(parts)

    def _describe_vault_choice(self, score: float) -> str:
        if score >= 70:
            return "The user consistently selects higher-risk vaults."
        if score <= 30:
            return "The user consistently selects lower-risk vaults."
        return "The user shows a balanced mix of vault risk levels."

    def _describe_hold(self, score: float) -> str:
        if score >= 70:
            return "The user holds through portfolio dips without withdrawing."
        if score <= 30:
            return "The user tends to withdraw during dips."
        return "The user's behaviour during dips is mixed."

    def _describe_dip_withdrawal(self, score: float) -> str:
        if score >= 70:
            return "Withdrawals rarely coincide with market dips."
        if score <= 30:
            return "Withdrawals frequently coincide with market dips, suggesting panic responses."
        return "Some withdrawals coincide with dips, but not consistently."

    def _describe_move(self, score: float) -> str:
        if score >= 70:
            return "Vault moves trend toward higher-risk, higher-yield positions."
        if score <= 30:
            return "Vault moves trend toward safer, lower-yield positions."
        return "Vault moves are balanced between safety and yield."
