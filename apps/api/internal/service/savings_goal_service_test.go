package service

import (
	"context"
	"testing"
	"time"

	"github.com/google/uuid"
	"github.com/shopspring/decimal"

	"github.com/suncrestlabs/nester/apps/api/internal/domain/savingsgoal"
)

type memorySavingsGoalRepo struct {
	goals            map[uuid.UUID]savingsgoal.SavingsGoal
	balances         map[uuid.UUID]decimal.Decimal
	depositsLast30Days map[uuid.UUID]decimal.Decimal
}

func newMemorySavingsGoalRepo() *memorySavingsGoalRepo {
	return &memorySavingsGoalRepo{
		goals:              make(map[uuid.UUID]savingsgoal.SavingsGoal),
		balances:           make(map[uuid.UUID]decimal.Decimal),
		depositsLast30Days: make(map[uuid.UUID]decimal.Decimal),
	}
}

func (m *memorySavingsGoalRepo) Create(_ context.Context, goal *savingsgoal.SavingsGoal) error {
	now := time.Now().UTC()
	goal.CreatedAt = now
	goal.UpdatedAt = now
	m.goals[goal.ID] = *goal
	return nil
}

func (m *memorySavingsGoalRepo) ListByUser(_ context.Context, userID uuid.UUID) ([]savingsgoal.SavingsGoal, error) {
	var out []savingsgoal.SavingsGoal
	for _, g := range m.goals {
		if g.UserID == userID {
			out = append(out, g)
		}
	}
	return out, nil
}

func (m *memorySavingsGoalRepo) GetByID(_ context.Context, id uuid.UUID) (*savingsgoal.SavingsGoal, error) {
	g, ok := m.goals[id]
	if !ok {
		return nil, savingsgoal.ErrGoalNotFound
	}
	return &g, nil
}

func (m *memorySavingsGoalRepo) Update(_ context.Context, goal *savingsgoal.SavingsGoal) error {
	if _, ok := m.goals[goal.ID]; !ok {
		return savingsgoal.ErrGoalNotFound
	}
	m.goals[goal.ID] = *goal
	return nil
}

func (m *memorySavingsGoalRepo) Delete(_ context.Context, id, userID uuid.UUID) error {
	g, ok := m.goals[id]
	if !ok || g.UserID != userID {
		return savingsgoal.ErrGoalNotFound
	}
	delete(m.goals, id)
	return nil
}

func (m *memorySavingsGoalRepo) SumVaultBalance(_ context.Context, userID uuid.UUID, _ string) (decimal.Decimal, error) {
	return m.balances[userID], nil
}

func (m *memorySavingsGoalRepo) SumUserDepositsSince(_ context.Context, userID uuid.UUID, _ string, _ time.Time) (decimal.Decimal, error) {
	return m.depositsLast30Days[userID], nil
}

func TestSavingsGoalService_GetVelocity_ZeroProgress(t *testing.T) {
	ctx := context.Background()
	userID := uuid.New()
	goalID := uuid.New()
	now := time.Date(2026, 6, 1, 12, 0, 0, 0, time.UTC)
	deadline := now.Add(10 * 24 * time.Hour)

	repo := newMemorySavingsGoalRepo()
	repo.goals[goalID] = savingsgoal.SavingsGoal{
		ID:           goalID,
		UserID:       userID,
		TargetAmount: decimal.NewFromInt(1000),
		Currency:     "USDC",
		Deadline:     deadline,
	}
	repo.balances[userID] = decimal.Zero
	repo.depositsLast30Days[userID] = decimal.Zero

	svc := NewSavingsGoalService(repo)
	svc.now = func() time.Time { return now }

	velocity, err := svc.GetVelocity(ctx, userID, goalID)
	if err != nil {
		t.Fatalf("GetVelocity() error = %v", err)
	}

	if !velocity.RemainingAmount.Equal(decimal.NewFromInt(1000)) {
		t.Fatalf("remaining = %s, want 1000", velocity.RemainingAmount)
	}
	if velocity.DaysRemaining != 10 {
		t.Fatalf("days_remaining = %d, want 10", velocity.DaysRemaining)
	}
	if !velocity.RequiredDailyUSDC.Equal(decimal.NewFromInt(100)) {
		t.Fatalf("required_daily = %s, want 100", velocity.RequiredDailyUSDC)
	}
	if !velocity.RequiredWeeklyUSDC.Equal(decimal.NewFromInt(700)) {
		t.Fatalf("required_weekly = %s, want 700", velocity.RequiredWeeklyUSDC)
	}
	if !velocity.RequiredMonthlyUSDC.Equal(decimal.NewFromInt(3000)) {
		t.Fatalf("required_monthly = %s, want 3000", velocity.RequiredMonthlyUSDC)
	}
	if velocity.OnTrack {
		t.Fatal("on_track = true, want false with zero deposits")
	}
	if !velocity.ProjectedShortfall.Equal(decimal.NewFromInt(1000)) {
		t.Fatalf("projected_shortfall = %s, want 1000", velocity.ProjectedShortfall)
	}
}

func TestSavingsGoalService_GetVelocity_HalfProgress(t *testing.T) {
	ctx := context.Background()
	userID := uuid.New()
	goalID := uuid.New()
	now := time.Date(2026, 6, 1, 12, 0, 0, 0, time.UTC)
	deadline := now.Add(10 * 24 * time.Hour)

	repo := newMemorySavingsGoalRepo()
	repo.goals[goalID] = savingsgoal.SavingsGoal{
		ID:           goalID,
		UserID:       userID,
		TargetAmount: decimal.NewFromInt(1000),
		Currency:     "USDC",
		Deadline:     deadline,
	}
	repo.balances[userID] = decimal.NewFromInt(500)
	repo.depositsLast30Days[userID] = decimal.NewFromInt(600) // $20/day average

	svc := NewSavingsGoalService(repo)
	svc.now = func() time.Time { return now }

	velocity, err := svc.GetVelocity(ctx, userID, goalID)
	if err != nil {
		t.Fatalf("GetVelocity() error = %v", err)
	}

	if !velocity.RemainingAmount.Equal(decimal.NewFromInt(500)) {
		t.Fatalf("remaining = %s, want 500", velocity.RemainingAmount)
	}
	if !velocity.RequiredDailyUSDC.Equal(decimal.NewFromInt(50)) {
		t.Fatalf("required_daily = %s, want 50", velocity.RequiredDailyUSDC)
	}
	if velocity.OnTrack {
		t.Fatal("on_track = true, want false with $20/day vs $50/day required")
	}
}

func TestSavingsGoalService_GetVelocity_OnTrackAtHalfProgress(t *testing.T) {
	ctx := context.Background()
	userID := uuid.New()
	goalID := uuid.New()
	now := time.Date(2026, 6, 1, 12, 0, 0, 0, time.UTC)
	deadline := now.Add(10 * 24 * time.Hour)

	repo := newMemorySavingsGoalRepo()
	repo.goals[goalID] = savingsgoal.SavingsGoal{
		ID:           goalID,
		UserID:       userID,
		TargetAmount: decimal.NewFromInt(1000),
		Currency:     "USDC",
		Deadline:     deadline,
	}
	repo.balances[userID] = decimal.NewFromInt(500)
	repo.depositsLast30Days[userID] = decimal.NewFromInt(1500) // $50/day average

	svc := NewSavingsGoalService(repo)
	svc.now = func() time.Time { return now }

	velocity, err := svc.GetVelocity(ctx, userID, goalID)
	if err != nil {
		t.Fatalf("GetVelocity() error = %v", err)
	}

	if !velocity.OnTrack {
		t.Fatal("on_track = false, want true")
	}
	if !velocity.ProjectedShortfall.IsZero() {
		t.Fatalf("projected_shortfall = %s, want empty", velocity.ProjectedShortfall)
	}
}

func TestSavingsGoalService_GetVelocity_CompletedGoal(t *testing.T) {
	ctx := context.Background()
	userID := uuid.New()
	goalID := uuid.New()
	now := time.Date(2026, 6, 1, 12, 0, 0, 0, time.UTC)
	deadline := now.Add(10 * 24 * time.Hour)

	repo := newMemorySavingsGoalRepo()
	repo.goals[goalID] = savingsgoal.SavingsGoal{
		ID:           goalID,
		UserID:       userID,
		TargetAmount: decimal.NewFromInt(1000),
		Currency:     "USDC",
		Deadline:     deadline,
	}
	repo.balances[userID] = decimal.NewFromInt(1200)

	svc := NewSavingsGoalService(repo)
	svc.now = func() time.Time { return now }

	velocity, err := svc.GetVelocity(ctx, userID, goalID)
	if err != nil {
		t.Fatalf("GetVelocity() error = %v", err)
	}

	if !velocity.OnTrack {
		t.Fatal("on_track = false, want true")
	}
	if !velocity.RemainingAmount.IsZero() {
		t.Fatalf("remaining = %s, want 0", velocity.RemainingAmount)
	}
	if velocity.DaysRemaining != 0 {
		t.Fatalf("days_remaining = %d, want 0", velocity.DaysRemaining)
	}
}

func TestSavingsGoalService_GetVelocity_PastDeadline(t *testing.T) {
	ctx := context.Background()
	userID := uuid.New()
	goalID := uuid.New()
	now := time.Date(2026, 6, 15, 12, 0, 0, 0, time.UTC)
	deadline := time.Date(2026, 6, 1, 12, 0, 0, 0, time.UTC)

	repo := newMemorySavingsGoalRepo()
	repo.goals[goalID] = savingsgoal.SavingsGoal{
		ID:           goalID,
		UserID:       userID,
		TargetAmount: decimal.NewFromInt(1000),
		Currency:     "USDC",
		Deadline:     deadline,
	}
	repo.balances[userID] = decimal.NewFromInt(200)

	svc := NewSavingsGoalService(repo)
	svc.now = func() time.Time { return now }

	_, err := svc.GetVelocity(ctx, userID, goalID)
	if err == nil {
		t.Fatal("GetVelocity() error = nil, want ErrGoalDeadlinePassed")
	}
	if err != savingsgoal.ErrGoalDeadlinePassed {
		t.Fatalf("GetVelocity() error = %v, want ErrGoalDeadlinePassed", err)
	}
}

func TestSavingsGoalService_GetVelocity_DeadlineToday(t *testing.T) {
	ctx := context.Background()
	userID := uuid.New()
	goalID := uuid.New()
	now := time.Date(2026, 6, 1, 9, 0, 0, 0, time.UTC)
	deadline := time.Date(2026, 6, 1, 23, 59, 0, 0, time.UTC)

	repo := newMemorySavingsGoalRepo()
	repo.goals[goalID] = savingsgoal.SavingsGoal{
		ID:           goalID,
		UserID:       userID,
		TargetAmount: decimal.NewFromInt(1000),
		Currency:     "USDC",
		Deadline:     deadline,
	}
	repo.balances[userID] = decimal.NewFromInt(400)

	svc := NewSavingsGoalService(repo)
	svc.now = func() time.Time { return now }

	velocity, err := svc.GetVelocity(ctx, userID, goalID)
	if err != nil {
		t.Fatalf("GetVelocity() error = %v", err)
	}

	if velocity.DaysRemaining != 0 {
		t.Fatalf("days_remaining = %d, want 0", velocity.DaysRemaining)
	}
	if !velocity.RequiredDailyUSDC.Equal(decimal.NewFromInt(600)) {
		t.Fatalf("required_daily = %s, want 600 (full remaining today)", velocity.RequiredDailyUSDC)
	}
}

func TestSavingsGoalService_GetVelocity_NotOwned(t *testing.T) {
	ctx := context.Background()
	ownerID := uuid.New()
	otherID := uuid.New()
	goalID := uuid.New()
	now := time.Date(2026, 6, 1, 12, 0, 0, 0, time.UTC)

	repo := newMemorySavingsGoalRepo()
	repo.goals[goalID] = savingsgoal.SavingsGoal{
		ID:           goalID,
		UserID:       ownerID,
		TargetAmount: decimal.NewFromInt(1000),
		Currency:     "USDC",
		Deadline:     now.Add(10 * 24 * time.Hour),
	}

	svc := NewSavingsGoalService(repo)
	svc.now = func() time.Time { return now }

	_, err := svc.GetVelocity(ctx, otherID, goalID)
	if err != savingsgoal.ErrGoalNotFound {
		t.Fatalf("GetVelocity() error = %v, want ErrGoalNotFound", err)
	}
}

func TestDaysUntilDeadline(t *testing.T) {
	now := time.Date(2026, 6, 1, 15, 0, 0, 0, time.UTC)
	deadline := time.Date(2026, 6, 11, 8, 0, 0, 0, time.UTC)
	if got := daysUntilDeadline(now, deadline); got != 10 {
		t.Fatalf("daysUntilDeadline() = %d, want 10", got)
	}
}
