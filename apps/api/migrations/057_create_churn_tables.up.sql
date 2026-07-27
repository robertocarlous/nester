CREATE TABLE churn_predictions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    risk_score      NUMERIC(5,4) NOT NULL,
    risk_level      VARCHAR(20) NOT NULL,
    features        JSONB NOT NULL DEFAULT '{}',
    top_risk_factors JSONB NOT NULL DEFAULT '[]',
    explanation     TEXT NOT NULL DEFAULT '',
    predicted_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_churn_predictions_user_id ON churn_predictions(user_id);
CREATE INDEX idx_churn_predictions_risk_level ON churn_predictions(risk_level);
CREATE INDEX idx_churn_predictions_predicted_at ON churn_predictions(predicted_at);

CREATE TABLE churn_interventions (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id          UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    intervention_type VARCHAR(50) NOT NULL,
    channel          VARCHAR(30) NOT NULL DEFAULT 'push',
    risk_score_at_send NUMERIC(5,4) NOT NULL DEFAULT 0,
    message_summary  TEXT NOT NULL DEFAULT '',
    outcome          VARCHAR(30),
    sent_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    outcome_recorded_at TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_churn_interventions_user_id ON churn_interventions(user_id);
CREATE INDEX idx_churn_interventions_type ON churn_interventions(intervention_type);
CREATE INDEX idx_churn_interventions_sent_at ON churn_interventions(sent_at);
