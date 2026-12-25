-- Shared table definitions. In PostgreSQL run inside the private tf_analytics
-- schema as documented in ANALYTICS.md. Never expose it via the Supabase API.
CREATE TABLE IF NOT EXISTS visits (
    id TEXT PRIMARY KEY NOT NULL,
    started BIGINT NOT NULL,
    source TEXT NOT NULL,
    city TEXT NOT NULL,
    country TEXT NOT NULL,
    network TEXT NOT NULL,
    browser TEXT NOT NULL,
    os TEXT NOT NULL,
    lat REAL,
    lon REAL
);
CREATE INDEX IF NOT EXISTS visits_started ON visits (started);

CREATE TABLE IF NOT EXISTS actions (
    visit_id TEXT NOT NULL REFERENCES visits(id) ON DELETE CASCADE,
    ts BIGINT NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    link TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS actions_session ON actions (visit_id);
