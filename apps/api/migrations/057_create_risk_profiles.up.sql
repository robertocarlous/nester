CREATE TABLE risk_profiles (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id               UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    risk_score            NUMERIC(5,2) NOT NULL,
    risk_band             VARCHAR(20) NOT NULL,
    stated_score          NUMERIC(5,2) NOT NULL,
    stated_band           VARCHAR(20) NOT NULL,
    revealed_score        NUMERIC(5,2) NOT NULL DEFAULT 50.0,
    revealed_band         VARCHAR(20) NOT NULL DEFAULT 'moderate',
    revealed_confidence   NUMERIC(3,2) NOT NULL DEFAULT 0.0,
    divergence_detected   BOOLEAN NOT NULL DEFAULT FALSE,
    explanation           TEXT NOT NULL DEFAULT '',
    questionnaire_answers JSONB NOT NULL DEFAULT '[]',
    version               INT NOT NULL DEFAULT 1,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX idx_risk_profiles_user_id ON risk_profiles(user_id);
CREATE INDEX idx_risk_profiles_risk_band ON risk_profiles(risk_band);
CREATE INDEX idx_risk_profiles_updated_at ON risk_profiles(updated_at);

CREATE TABLE risk_profile_snapshots (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    risk_score      NUMERIC(5,2) NOT NULL,
    risk_band       VARCHAR(20) NOT NULL,
    version         INT NOT NULL,
    reason          VARCHAR(50) NOT NULL,
    recorded_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_risk_profile_snapshots_user_id ON risk_profile_snapshots(user_id);
CREATE INDEX idx_risk_profile_snapshots_recorded_at ON risk_profile_snapshots(recorded_at);
