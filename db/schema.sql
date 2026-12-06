CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS trials (
    nct_id        TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    status        TEXT,
    summary       TEXT,
    conditions    TEXT[],
    sex           TEXT,              -- ALL / FEMALE / MALE
    min_age_years REAL,              -- NULL = no lower limit
    max_age_years REAL,              -- NULL = no upper limit
    last_updated  DATE,
    raw_json      JSONB,
    ingested_at   TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS trial_locations (
    id        SERIAL PRIMARY KEY,
    nct_id    TEXT REFERENCES trials(nct_id) ON DELETE CASCADE,
    facility  TEXT,
    city      TEXT,
    state     TEXT,
    country   TEXT,
    status    TEXT,
    lat       DOUBLE PRECISION,
    lon       DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS trial_chunks (
    id          SERIAL PRIMARY KEY,
    nct_id      TEXT REFERENCES trials(nct_id) ON DELETE CASCADE,
    chunk_type  TEXT,                -- inclusion / exclusion / summary
    chunk_text  TEXT NOT NULL,
    embedding   vector(384),
    tsv         tsvector GENERATED ALWAYS AS (to_tsvector('english', chunk_text)) STORED
);

CREATE INDEX IF NOT EXISTS idx_chunks_tsv ON trial_chunks USING GIN (tsv);
CREATE INDEX IF NOT EXISTS idx_trials_status ON trials(status);
CREATE INDEX IF NOT EXISTS idx_loc_country ON trial_locations(country);
CREATE INDEX IF NOT EXISTS idx_chunks_emb ON trial_chunks USING hnsw (embedding vector_cosine_ops);