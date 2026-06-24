package handler

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/suncrestlabs/nester/apps/api/internal/middleware"
	"github.com/suncrestlabs/nester/apps/api/internal/service"
	"github.com/suncrestlabs/nester/apps/api/pkg/response"
)

type mockYieldService struct {
	detail service.ProtocolDetail
	err    error
}

func (m *mockYieldService) GetYieldOpportunities(_ context.Context, _ string, _ int) ([]service.YieldPool, error) {
	return nil, nil
}

func (m *mockYieldService) GetProtocolDetail(_ context.Context, protocol string) (service.ProtocolDetail, error) {
	if m.err != nil {
		return service.ProtocolDetail{}, m.err
	}
	return m.detail, nil
}

func TestYieldHandler_ProtocolDetail_KnownProtocol(t *testing.T) {
	h := NewYieldHandler(&mockYieldService{
		detail: service.ProtocolDetail{
			Protocol: "blend",
			Pools: []service.YieldPool{
				{Pool: "pool-1", Project: "blend", Symbol: "USDC", APY: 8.23, RiskScore: 18},
			},
		},
	})

	mux := http.NewServeMux()
	h.Register(mux)
	server := httptest.NewServer(middleware.Logging(slog.New(slog.NewTextHandler(io.Discard, nil)))(mux))
	defer server.Close()

	resp, err := http.Get(server.URL + "/api/v1/yield-opportunities/blend")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		t.Fatalf("status = %d, want 200", resp.StatusCode)
	}

	var envelope response.Response
	if err := json.NewDecoder(resp.Body).Decode(&envelope); err != nil {
		t.Fatal(err)
	}
	if !envelope.Success {
		t.Fatal("expected success response")
	}
}

func TestYieldHandler_ProtocolDetail_UnknownProtocol(t *testing.T) {
	h := NewYieldHandler(&mockYieldService{
		err: service.ErrProtocolNotFound,
	})

	mux := http.NewServeMux()
	h.Register(mux)
	server := httptest.NewServer(mux)
	defer server.Close()

	resp, err := http.Get(server.URL + "/api/v1/yield-opportunities/unknown")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusNotFound {
		t.Fatalf("status = %d, want 404", resp.StatusCode)
	}

	var envelope response.Response
	if err := json.NewDecoder(resp.Body).Decode(&envelope); err != nil {
		t.Fatal(err)
	}
	if envelope.Success {
		t.Fatal("expected error response")
	}
	if envelope.Error == nil || envelope.Error.Code != "PROTOCOL_NOT_FOUND" {
		t.Fatalf("error code = %v, want PROTOCOL_NOT_FOUND", envelope.Error)
	}
}
