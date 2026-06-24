package service

import (
	"context"
	"fmt"
	"strings"
	"time"

	"github.com/google/uuid"
	"github.com/shopspring/decimal"

	"github.com/suncrestlabs/nester/apps/api/internal/domain/savingsgoal"
)

type SavingsGoalService struct {
	repo savingsgoal.Repository
	now  func() time.Time
}

func NewSavingsGoalService(repo savingsgoal.Repository) *SavingsGoalService {
	return &SavingsGoalService{
		repo: repo,
		now:  func() time.Time { return time.Now().UTC() },
	}
}

type CreateSavingsGoalInput struct {
	TargetAmount decimal.Decimal `json:"target_amount"`
	Currency     string          `json:"currency"`
	Deadline     time.Time       `json:"deadline"`
	Description  string          `json:"description"`
}

type UpdateSavingsGoalInput struct {
	TargetAmount *decimal.Decimal `json:"target_amount"`
	Currency     *string          `json:"currency"`
	Deadline     *time.Time       `json:"deadline"`
	Description  *string          `json:"description"`
}

func (s *SavingsGoalService) Create(ctx context.Context, userID uuid.UUID, in CreateSavingsGoalInput) (savingsgoal.SavingsGoal, error) {
	if err := validateSavingsGoalInput(in.TargetAmount, in.Currency, in.Deadline); err != nil {
		return savingsgoal.SavingsGoal{}, err
	}
	goal := &savingsgoal.SavingsGoal{
		ID:           uuid.New(),
		UserID:       userID,
		TargetAmount: in.TargetAmount,
		Currency:     strings.ToUpper(strings.TrimSpace(in.Currency)),
		Deadline:     in.Deadline.UTC(),
		Description:  strings.TrimSpace(in.Description),
	}
	if err := s.repo.Create(ctx, goal); err != nil {
		return savingsgoal.SavingsGoal{}, err
	}
	return s.enrichProgress(ctx, *goal)
}

func (s *SavingsGoalService) Get(ctx context.Context, userID, goalID uuid.UUID) (savingsgoal.SavingsGoal, error) {
	goal, err := s.repo.GetByID(ctx, goalID)
	if err != nil {
		return savingsgoal.SavingsGoal{}, err
	}
	if goal.UserID != userID {
		return savingsgoal.SavingsGoal{}, savingsgoal.ErrGoalNotFound
	}
	return s.enrichProgress(ctx, *goal)
}

func (s *SavingsGoalService) List(ctx context.Context, userID uuid.UUID) ([]savingsgoal.SavingsGoal, error) {
	goals, err := s.repo.ListByUser(ctx, userID)
	if err != nil {
		return nil, err
	}
	out := make([]savingsgoal.SavingsGoal, 0, len(goals))
	for _, g := range goals {
		enriched, err := s.enrichProgress(ctx, g)
		if err != nil {
			return nil, err
		}
		out = append(out, enriched)
	}
	return out, nil
}

func (s *SavingsGoalService) Update(ctx context.Context, userID, goalID uuid.UUID, in UpdateSavingsGoalInput) (savingsgoal.SavingsGoal, error) {
	goal, err := s.repo.GetByID(ctx, goalID)
	if err != nil {
		return savingsgoal.SavingsGoal{}, err
	}
	if goal.UserID != userID {
		return savingsgoal.SavingsGoal{}, savingsgoal.ErrGoalNotFound
	}
	if in.TargetAmount != nil {
		goal.TargetAmount = *in.TargetAmount
	}
	if in.Currency != nil {
		goal.Currency = strings.ToUpper(strings.TrimSpace(*in.Currency))
	}
	if in.Deadline != nil {
		goal.Deadline = in.Deadline.UTC()
	}
	if in.Description != nil {
		goal.Description = strings.TrimSpace(*in.Description)
	}
	if err := validateSavingsGoalInput(goal.TargetAmount, goal.Currency, goal.Deadline); err != nil {
		return savingsgoal.SavingsGoal{}, err
	}
	if err := s.repo.Update(ctx, goal); err != nil {
		return savingsgoal.SavingsGoal{}, err
	}
	return s.enrichProgress(ctx, *goal)
}

func (s *SavingsGoalService) Delete(ctx context.Context, userID, goalID uuid.UUID) error {
	return s.repo.Delete(ctx, goalID, userID)
}

func (s *SavingsGoalService) GetVelocity(ctx context.Context, userID, goalID uuid.UUID) (savingsgoal.SavingsVelocity, error) {
	goal, err := s.repo.GetByID(ctx, goalID)
	if err != nil {
		return savingsgoal.SavingsVelocity{}, err
	}
	if goal.UserID != userID {
		return savingsgoal.SavingsVelocity{}, savingsgoal.ErrGoalNotFound
	}

	enriched, err := s.enrichProgress(ctx, *goal)
	if err != nil {
		return savingsgoal.SavingsVelocity{}, err
	}

	now := s.now()
	if now.After(enriched.Deadline) {
		return savingsgoal.SavingsVelocity{}, savingsgoal.ErrGoalDeadlinePassed
	}

	remaining := enriched.TargetAmount.Sub(enriched.CurrentAmount)
	if remaining.IsNegative() {
		remaining = decimal.Zero
	}

	if enriched.CurrentAmount.GreaterThanOrEqual(enriched.TargetAmount) || !remaining.IsPositive() {
		return savingsgoal.SavingsVelocity{
			GoalID:          enriched.ID,
			RemainingAmount: decimal.Zero,
			DaysRemaining:   0,
			OnTrack:         true,
		}, nil
	}

	daysRemaining := daysUntilDeadline(now, enriched.Deadline)
	requiredDaily := remaining
	if daysRemaining > 0 {
		requiredDaily = remaining.Div(decimal.NewFromInt(int64(daysRemaining)))
	}

	velocity := savingsgoal.SavingsVelocity{
		GoalID:              enriched.ID,
		RemainingAmount:     remaining,
		DaysRemaining:       daysRemaining,
		RequiredDailyUSDC:   requiredDaily,
		RequiredWeeklyUSDC:  requiredDaily.Mul(decimal.NewFromInt(7)),
		RequiredMonthlyUSDC: requiredDaily.Mul(decimal.NewFromInt(30)),
	}

	since := now.Add(-30 * 24 * time.Hour)
	totalDeposits, err := s.repo.SumUserDepositsSince(ctx, userID, enriched.Currency, since)
	if err != nil {
		return savingsgoal.SavingsVelocity{}, err
	}
	avgDaily := totalDeposits.Div(decimal.NewFromInt(30))
	velocity.OnTrack = avgDaily.GreaterThanOrEqual(requiredDaily)

	if !velocity.OnTrack {
		projected := enriched.CurrentAmount
		if daysRemaining > 0 {
			projected = projected.Add(avgDaily.Mul(decimal.NewFromInt(int64(daysRemaining))))
		}
		shortfall := enriched.TargetAmount.Sub(projected)
		if shortfall.IsPositive() {
			velocity.ProjectedShortfall = shortfall
		}
	}

	return velocity, nil
}

func (s *SavingsGoalService) enrichProgress(ctx context.Context, goal savingsgoal.SavingsGoal) (savingsgoal.SavingsGoal, error) {
	balance, err := s.repo.SumVaultBalance(ctx, goal.UserID, goal.Currency)
	if err != nil {
		return savingsgoal.SavingsGoal{}, err
	}
	goal.CurrentAmount = balance
	if goal.TargetAmount.IsPositive() {
		pct, _ := balance.Div(goal.TargetAmount).Mul(decimal.NewFromInt(100)).Float64()
		if pct > 100 {
			pct = 100
		}
		if pct < 0 {
			pct = 0
		}
		goal.ProgressPct = pct
	}
	return goal, nil
}

func daysUntilDeadline(now, deadline time.Time) int {
	nowDay := now.UTC().Truncate(24 * time.Hour)
	deadlineDay := deadline.UTC().Truncate(24 * time.Hour)
	days := int(deadlineDay.Sub(nowDay).Hours() / 24)
	if days < 0 {
		return 0
	}
	return days
}

func validateSavingsGoalInput(target decimal.Decimal, currency string, deadline time.Time) error {
	if !target.IsPositive() {
		return fmt.Errorf("%w: target_amount must be positive", savingsgoal.ErrInvalidGoal)
	}
	currency = strings.TrimSpace(currency)
	if currency == "" {
		return fmt.Errorf("%w: currency is required", savingsgoal.ErrInvalidGoal)
	}
	if deadline.Before(time.Now().UTC()) {
		return fmt.Errorf("%w: deadline must be in the future", savingsgoal.ErrInvalidGoal)
	}
	return nil
}
