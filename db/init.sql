-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Articles table
CREATE TABLE IF NOT EXISTS articles (
    id SERIAL PRIMARY KEY,
    title TEXT NOT NULL,
    content TEXT,
    source TEXT,
    url TEXT,
    published_at TIMESTAMPTZ DEFAULT NOW(),
    theme TEXT,
    sentiment FLOAT DEFAULT 0,
    source_tier INTEGER DEFAULT 5,
    embedding vector(1536),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Themes table
CREATE TABLE IF NOT EXISTS themes (
    id SERIAL PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    article_count INT DEFAULT 0,
    trend_score FLOAT DEFAULT 0,
    status TEXT DEFAULT 'neutral',
    last_updated TIMESTAMPTZ DEFAULT NOW()
);

-- Risk implications table
CREATE TABLE IF NOT EXISTS risk_implications (
    id SERIAL PRIMARY KEY,
    theme_id INT REFERENCES themes(id),
    implication TEXT NOT NULL,
    asset_class TEXT,
    severity TEXT DEFAULT 'medium',
    sources_json TEXT DEFAULT '[]',
    confidence FLOAT DEFAULT 0.0,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS articles_title_trgm ON articles USING GIN (title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS articles_theme_idx ON articles (theme);
CREATE INDEX IF NOT EXISTS articles_published_idx ON articles (published_at DESC);

-- ── Seed themes with correct names ───────────────────────────────────────────
INSERT INTO themes (name, article_count, trend_score, status) VALUES
    ('US Inflation',                              0, 0, 'neutral'),
    ('Federal Reserve Policy',                    0, 0, 'neutral'),
    ('China Economic Slowdown',                   0, 0, 'neutral'),
    ('US Tariffs & Trade War',                    0, 0, 'neutral'),
    ('Japan Yield Curve Control & BoJ Policy',    0, 0, 'neutral'),
    ('Southeast Asia Capital Flows',              0, 0, 'neutral'),
    ('Blockchain & Digital Assets',               0, 0, 'neutral')
ON CONFLICT (name) DO NOTHING;

-- ── Safe migrations ───────────────────────────────────────────────────────────
ALTER TABLE risk_implications ADD COLUMN IF NOT EXISTS sources_json TEXT DEFAULT '[]';
ALTER TABLE risk_implications ADD COLUMN IF NOT EXISTS confidence FLOAT DEFAULT 0.0;
ALTER TABLE articles ADD COLUMN IF NOT EXISTS source_tier INTEGER DEFAULT 5;
