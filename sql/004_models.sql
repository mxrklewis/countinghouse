-- =====================================================================================
-- 004 model registry. artifacts are signed (hmac) and verified before they are loaded.
-- =====================================================================================

CREATE TABLE IF NOT EXISTS model_registry (
    tenant_id       UUID NOT NULL,
    id              UUID NOT NULL DEFAULT gen_random_uuid(),
    name            TEXT NOT NULL,                     -- e.g. 'churn'
    version         TEXT NOT NULL,
    estimator       TEXT NOT NULL,                     -- logistic | hgb | survival_km
    horizon_days    INT NOT NULL,
    mode            TEXT NOT NULL DEFAULT 'shadow' CHECK (mode IN ('shadow', 'active')),
    is_current      BOOLEAN NOT NULL DEFAULT FALSE,    -- the model used for scoring
    feature_names   JSONB NOT NULL,
    metrics         JSONB NOT NULL,
    n_train         INT,
    n_valid         INT,
    artifact        BYTEA NOT NULL,
    signature       TEXT NOT NULL,
    trained_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (id),
    UNIQUE (tenant_id, name, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_model_current ON model_registry (tenant_id, name) WHERE is_current;
