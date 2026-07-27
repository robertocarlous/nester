from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any


class ChurnRiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass(slots=True)
class DepositEvent:
    """A deposit or transaction event used for churn feature extraction."""

    occurred_at: datetime
    amount: float
    event_type: str = "deposit"


@dataclass(slots=True)
class ChurnFeatures:
    """Leading-indicator features extracted from a user's savings activity."""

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


@dataclass(slots=True)
class ChurnPrediction:
    """Calibrated churn-risk prediction with explainability."""

    user_id: str
    risk_score: float
    risk_level: ChurnRiskLevel
    features: ChurnFeatures
    top_risk_factors: list[str]
    explanation: str
    predicted_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass(slots=True)
class InterventionRecord:
    """A recorded retention intervention attempt."""

    intervention_id: str
    user_id: str
    intervention_type: str
    channel: str
    sent_at: datetime
    risk_score_at_send: float
    message_summary: str = ""
    outcome: str | None = None
    outcome_recorded_at: datetime | None = None


# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------

_DORMANT_RECENCY_DAYS = 45
_HIGH_RISK_RECENCY_DAYS = 30
_MEDIUM_RISK_RECENCY_DAYS = 14
_MIN_DEPOSITS_FOR_TREND = 3

# Intervention rate-limiting: max interventions per user within a time window
_INTERVENTION_COOLDOWN_DAYS = 7
_MAX_INTERVENTIONS_PER_WINDOW = 2


class ChurnPredictionService:
    """Predict savings-account churn risk from deterministic behavioral signals.

    Churn in a savings context means the user stops depositing and disengages.
    The model is intentionally simple and interpretable: a weighted linear
    combination of hand-crafted features mapped to a calibrated probability.
    LLM calls are used *only* for generating personalized intervention copy.
    """

    def __init__(self) -> None:
        self._risk_descriptions = {
            ChurnRiskLevel.LOW: "Your savings habit looks healthy.",
            ChurnRiskLevel.MEDIUM: "Some early signals suggest slowing activity.",
            ChurnRiskLevel.HIGH: "Your deposit activity has declined significantly.",
            ChurnRiskLevel.CRITICAL: "You appear to be at risk of stopping your savings journey.",
        }

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def predict(
        self,
        user_id: str,
        deposits: list[DepositEvent],
        engagement_events: list[DepositEvent],
        goals_completed: int,
        goals_total: int,
        streak_current: int,
        streak_longest: int,
        account_created_at: datetime,
        now: datetime | None = None,
    ) -> ChurnPrediction:
        now = now or datetime.now(timezone.utc)
        features = self._compute_features(
            deposits=deposits,
            engagement_events=engagement_events,
            goals_completed=goals_completed,
            goals_total=goals_total,
            streak_current=streak_current,
            streak_longest=streak_longest,
            account_created_at=account_created_at,
            now=now,
        )
        risk_score = self._compute_risk_score(features)
        risk_level = self._score_to_level(risk_score)
        top_factors = self._top_risk_factors(features)
        explanation = self._build_explanation(risk_level, top_factors, features)

        return ChurnPrediction(
            user_id=user_id,
            risk_score=round(risk_score, 4),
            risk_level=risk_level,
            features=features,
            top_risk_factors=top_factors,
            explanation=explanation,
            predicted_at=now,
        )

    def should_trigger_intervention(
        self,
        prediction: ChurnPrediction,
        recent_interventions: list[InterventionRecord],
        now: datetime | None = None,
    ) -> bool:
        """Decide whether to send a retention intervention right now."""
        now = now or datetime.now(timezone.utc)

        if prediction.risk_level in (ChurnRiskLevel.LOW, ChurnRiskLevel.MEDIUM):
            return False

        cutoff = datetime(
            now.year, now.month, now.day, tzinfo=timezone.utc
        ) - timedelta(days=_INTERVENTION_COOLDOWN_DAYS)

        recent = [
            i for i in recent_interventions
            if i.sent_at >= cutoff and i.user_id == prediction.user_id
        ]

        # Critical risk overrides rate limits — always send
        if prediction.risk_level == ChurnRiskLevel.CRITICAL:
            return True

        if len(recent) >= _MAX_INTERVENTIONS_PER_WINDOW:
            return False

        recent_types = {i.intervention_type for i in recent}
        return prediction.risk_level == ChurnRiskLevel.HIGH and len(recent_types) < 2

    def select_intervention_type(
        self,
        prediction: ChurnPrediction,
        recent_interventions: list[InterventionRecord],
    ) -> str:
        """Pick the best intervention type given recent history."""
        recent_types = [i.intervention_type for i in recent_interventions]

        if prediction.features.streak_current > 0 and "streak_reminder" not in recent_types:
            return "streak_reminder"
        if prediction.features.goal_progress_ratio > 0 and "goal_nudge" not in recent_types:
            return "goal_nudge"
        if prediction.features.dormant_score >= 0.7 and "win_back" not in recent_types:
            return "win_back"
        if "deposit_celebration" not in recent_types:
            return "deposit_celebration"
        return "general_encouragement"

    def build_intervention_prompt(
        self,
        prediction: ChurnPrediction,
        intervention_type: str,
        user_name: str = "there",
    ) -> str:
        """Build a prompt for the LLM to generate personalized intervention copy."""
        features = prediction.features
        context_lines = [
            f"User: {user_name}",
            f"Risk level: {prediction.risk_level.value}",
            f"Days since last deposit: {features.deposit_recency_days}",
            f"Current streak: {features.streak_current} weeks",
            f"Goal progress: {features.goal_progress_ratio:.0%}",
            f"Top risk factors: {', '.join(prediction.top_risk_factors)}",
            f"Intervention type: {intervention_type}",
        ]
        return (
            "You are a friendly savings coach for Nester, a savings platform.\n"
            "Write a short, warm, encouraging message (2-3 sentences max) for a user "
            "who is at risk of stopping their savings habit.\n\n"
            + "\n".join(context_lines)
            + "\n\nRules:\n"
            "- Be empathetic, not guilt-tripping.\n"
            "- Mention a specific positive signal when possible.\n"
            "- End with one small actionable suggestion.\n"
            "- Do NOT use emojis.\n"
            "- Do NOT mention risk scores or churn.\n"
        )

    def generate_intervention_text(
        self,
        prediction: ChurnPrediction,
        intervention_type: str,
        llm_response: str,
    ) -> str:
        """Validate and sanitise LLM-generated intervention copy."""
        text = llm_response.strip()
        if len(text) > 500:
            text = text[:500].rsplit(" ", 1)[0] + "."
        if not text:
            return self._fallback_intervention(prediction, intervention_type)
        return text

    def _fallback_intervention(self, prediction: ChurnPrediction, intervention_type: str) -> str:
        if intervention_type == "streak_reminder":
            return (
                f"You're on a {prediction.features.streak_current}-week saving streak. "
                "Keep the momentum going with a small deposit today."
            )
        if intervention_type == "goal_nudge":
            pct = prediction.features.goal_progress_ratio
            return (
                f"You're {pct:.0%} of the way to your goal. "
                "Even a small top-up keeps you on track."
            )
        if intervention_type == "win_back":
            return (
                "We noticed it's been a while since your last deposit. "
                "Even $5 can restart your savings momentum."
            )
        return (
            "Every deposit counts toward your financial goals. "
            "Consider setting up a recurring deposit to stay on track."
        )

    # ------------------------------------------------------------------
    # Feature extraction
    # ------------------------------------------------------------------

    def _compute_features(
        self,
        deposits: list[DepositEvent],
        engagement_events: list[DepositEvent],
        goals_completed: int,
        goals_total: int,
        streak_current: int,
        streak_longest: int,
        account_created_at: datetime,
        now: datetime,
    ) -> ChurnFeatures:
        tenure_days = max(0, int((now - account_created_at).days))

        if deposits:
            sorted_deposits = sorted(deposits, key=lambda d: d.occurred_at)
            recency_days = max(0, int((now - sorted_deposits[-1].occurred_at).days))
            amounts = [d.amount for d in sorted_deposits]
            avg_amount = sum(amounts) / len(amounts)
            last_amount = amounts[-1]

            if len(amounts) >= 2:
                mean_amt = avg_amount
                variance = sum((a - mean_amt) ** 2 for a in amounts) / len(amounts)
                cv = (variance ** 0.5) / (mean_amt or 1.0)
            else:
                cv = 0.0

            frequency_score = self._compute_frequency_score(sorted_deposits, now)
            trend = self._compute_deposit_trend(sorted_deposits)
        else:
            recency_days = tenure_days if tenure_days > 0 else 999
            avg_amount = 0.0
            last_amount = 0.0
            cv = 0.0
            frequency_score = 0.0
            trend = -1.0

        engagement_score = min(1.0, len(engagement_events) / 5.0)
        streak_strength = self._compute_streak_strength(streak_current, streak_longest)
        goal_progress_ratio = goals_completed / max(goals_total, 1)
        dormant_score = self._compute_dormant_score(recency_days, frequency_score, engagement_score)

        last_goal_event = self._last_goal_event_time(deposit_events=deposits, engagement_events=engagement_events)
        days_since_goal_activity = max(0, int((now - last_goal_event).days)) if last_goal_event else tenure_days

        return ChurnFeatures(
            deposit_frequency_score=frequency_score,
            deposit_recency_days=recency_days,
            deposit_trend=trend,
            average_deposit_amount=avg_amount,
            deposit_amount_cv=cv,
            streak_current=streak_current,
            streak_longest=streak_longest,
            streak_strength=streak_strength,
            engagement_score=engagement_score,
            goal_progress_ratio=goal_progress_ratio,
            dormant_score=dormant_score,
            tenure_days=tenure_days,
            last_deposit_amount=last_amount,
            days_since_last_goal_activity=days_since_goal_activity,
        )

    def _compute_frequency_score(self, sorted_deposits: list[DepositEvent], now: datetime) -> float:
        if len(sorted_deposits) < 2:
            return 0.3 if sorted_deposits else 0.0
        intervals = []
        for i in range(1, len(sorted_deposits)):
            delta = max(1, int((sorted_deposits[i].occurred_at - sorted_deposits[i - 1].occurred_at).days))
            intervals.append(delta)
        median = sorted(intervals)[len(intervals) // 2]
        if median <= 7:
            return 1.0
        if median <= 14:
            return 0.8
        if median <= 30:
            return 0.5
        if median <= 60:
            return 0.3
        return 0.1

    def _compute_deposit_trend(self, sorted_deposits: list[DepositEvent]) -> float:
        """Compare recent half of deposits vs earlier half by count-normalised total."""
        if len(sorted_deposits) < _MIN_DEPOSITS_FOR_TREND:
            return 0.0
        mid = len(sorted_deposits) // 2
        earlier = sorted_deposits[:mid]
        recent = sorted_deposits[mid:]
        earlier_total = sum(d.amount for d in earlier) / max(len(earlier), 1)
        recent_total = sum(d.amount for d in recent) / max(len(recent), 1)
        if earlier_total == 0:
            return 1.0 if recent_total > 0 else 0.0
        raw = (recent_total - earlier_total) / earlier_total
        return max(-1.0, min(1.0, raw))

    def _compute_streak_strength(self, current: int, longest: int) -> float:
        return min(1.0, (current / 7.0) * 0.6 + (longest / 30.0) * 0.4)

    def _compute_dormant_score(self, recency_days: int, frequency: float, engagement: float) -> float:
        base = max(0.0, 1.0 - min(1.0, frequency + engagement * 0.5))
        if recency_days > _DORMANT_RECENCY_DAYS:
            base = max(base, min(1.0, recency_days / 90.0))
        elif recency_days > _HIGH_RISK_RECENCY_DAYS:
            base = max(base, 0.4)
        return round(base, 4)

    def _last_goal_event_time(
        self,
        deposit_events: list[DepositEvent],
        engagement_events: list[DepositEvent],
    ) -> datetime | None:
        all_events = [
            e for e in deposit_events + engagement_events
            if e.event_type in ("goal_completed", "goal_progress", "engagement")
        ]
        if not all_events:
            return None
        return max(e.occurred_at for e in all_events)

    # ------------------------------------------------------------------
    # Scoring
    # ------------------------------------------------------------------

    def _compute_risk_score(self, features: ChurnFeatures) -> float:
        """Weighted linear model producing a 0-1 risk score (1 = highest risk)."""
        w = {
            "recency": 0.25,
            "frequency": 0.20,
            "trend": 0.15,
            "dormant": 0.15,
            "streak": 0.10,
            "engagement": 0.10,
            "goal": 0.05,
        }
        recency_risk = min(1.0, features.deposit_recency_days / 60.0)
        frequency_risk = 1.0 - features.deposit_frequency_score
        trend_risk = max(0.0, -features.deposit_trend)  # negative trend = risk
        dormant_risk = features.dormant_score
        streak_risk = 1.0 - features.streak_strength
        engagement_risk = 1.0 - features.engagement_score
        goal_risk = 1.0 - features.goal_progress_ratio

        score = (
            w["recency"] * recency_risk
            + w["frequency"] * frequency_risk
            + w["trend"] * trend_risk
            + w["dormant"] * dormant_risk
            + w["streak"] * streak_risk
            + w["engagement"] * engagement_risk
            + w["goal"] * goal_risk
        )
        return max(0.0, min(1.0, score))

    def _score_to_level(self, score: float) -> ChurnRiskLevel:
        if score >= 0.75:
            return ChurnRiskLevel.CRITICAL
        if score >= 0.50:
            return ChurnRiskLevel.HIGH
        if score >= 0.25:
            return ChurnRiskLevel.MEDIUM
        return ChurnRiskLevel.LOW

    def _top_risk_factors(self, features: ChurnFeatures, n: int = 3) -> list[str]:
        factors: list[tuple[float, str]] = []
        if features.deposit_recency_days >= _HIGH_RISK_RECENCY_DAYS:
            factors.append((features.deposit_recency_days / 60.0, f"No deposit in {features.deposit_recency_days} days"))
        if features.deposit_frequency_score < 0.3:
            factors.append((1.0 - features.deposit_frequency_score, "Irregular deposit pattern"))
        if features.deposit_trend < -0.2:
            factors.append((abs(features.deposit_trend), "Declining deposit amounts"))
        if features.dormant_score >= 0.5:
            factors.append((features.dormant_score, "Rising dormancy signal"))
        if features.streak_current == 0 and features.streak_longest > 2:
            factors.append((1.0, "Active streak broken"))
        if features.engagement_score < 0.2:
            factors.append((1.0 - features.engagement_score, "Low app engagement"))
        if features.goal_progress_ratio < 0.2 and features.days_since_last_goal_activity > 30:
            factors.append((1.0 - features.goal_progress_ratio, "Stalled goal progress"))
        factors.sort(key=lambda x: x[0], reverse=True)
        return [label for _, label in factors[:n]]

    def _build_explanation(
        self,
        risk_level: ChurnRiskLevel,
        top_factors: list[str],
        features: ChurnFeatures,
    ) -> str:
        base = self._risk_descriptions[risk_level]
        if not top_factors:
            return base
        return f"{base} Key factors: {'; '.join(top_factors)}."
