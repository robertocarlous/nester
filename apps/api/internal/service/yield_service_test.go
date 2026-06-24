package service

import (
	"context"
	"testing"
)

func TestYieldService_GetProtocolDetail_KnownProtocol(t *testing.T) {
	svc := NewYieldService("")
	svc.toCache("Stellar", []YieldPool{
		{Pool: "pool-1", Project: "blend", Symbol: "USDC", APY: 6.0, APYBase: 5.0, TVLUsd: 2_000_000, Chain: "Stellar", RiskScore: 40},
		{Pool: "pool-2", Project: "aqua", Symbol: "XLM", APY: 9.0, Chain: "Stellar", RiskScore: 40},
		{Pool: "pool-3", Project: "blend", Symbol: "XLM", APY: 8.0, APYBase: 7.0, TVLUsd: 5_000_000, Chain: "Stellar", RiskScore: 40},
	})

	detail, err := svc.GetProtocolDetail(context.Background(), "BLEND")
	if err != nil {
		t.Fatalf("GetProtocolDetail() error = %v", err)
	}

	if detail.Protocol != "blend" {
		t.Fatalf("protocol = %q, want blend", detail.Protocol)
	}
	if len(detail.Pools) != 2 {
		t.Fatalf("len(pools) = %d, want 2", len(detail.Pools))
	}
	if detail.Pools[0].Pool != "pool-3" || detail.Pools[0].APY != 8.0 {
		t.Fatalf("first pool = %+v, want pool-3 with APY 8.0", detail.Pools[0])
	}
	if detail.Pools[1].Pool != "pool-1" || detail.Pools[1].APY != 6.0 {
		t.Fatalf("second pool = %+v, want pool-1 with APY 6.0", detail.Pools[1])
	}
	if detail.Pools[0].RiskScore == 0 {
		t.Fatal("expected risk_score on pool")
	}
}

func TestYieldService_GetProtocolDetail_UnknownProtocol(t *testing.T) {
	svc := NewYieldService("")
	svc.toCache("Stellar", []YieldPool{
		{Pool: "pool-1", Project: "blend", Symbol: "USDC", APY: 6.0, Chain: "Stellar"},
	})

	_, err := svc.GetProtocolDetail(context.Background(), "ultrastellar")
	if err != ErrProtocolNotFound {
		t.Fatalf("GetProtocolDetail() error = %v, want ErrProtocolNotFound", err)
	}
}

func TestYieldService_GetProtocolDetail_UsesSharedCache(t *testing.T) {
	svc := NewYieldService("")
	svc.toCache("Stellar", []YieldPool{
		{Pool: "pool-1", Project: "blend", Symbol: "USDC", APY: 6.0, Chain: "Stellar"},
	})

	if _, err := svc.GetYieldOpportunities(context.Background(), "Stellar", 20); err != nil {
		t.Fatalf("GetYieldOpportunities() error = %v", err)
	}

	detail, err := svc.GetProtocolDetail(context.Background(), "blend")
	if err != nil {
		t.Fatalf("GetProtocolDetail() error = %v", err)
	}
	if len(detail.Pools) != 1 {
		t.Fatalf("len(pools) = %d, want 1", len(detail.Pools))
	}
}
