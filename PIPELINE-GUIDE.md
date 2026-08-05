# Pipeline Guide — Themes, Ingestion, and Customisation

How to add/remove macro themes, trigger ingestion, and modify each stage of the pipeline.

---

## Part 1 · How the pipeline actually works

```
POST /api/news/ingest  (or the 4-hourly scheduler)
        │
        ▼
STEP 1  fetch_and_store_news()          news.py:1141
        asyncio.gather over 5 fetchers → ~270 raw articles
        │
        ▼
STEP 2  prepare_article()               news.py:636
        · title length / "[Removed]" check
        · is_allowed_source()   → domain whitelist/blacklist
        · classify_theme()      → theme name, or "Other" → DROPPED
        · dedup: exact URL → exact title → Levenshtein >0.75
        │
        ▼
STEP 3  finbert_batch_score()           sentiment_engine.py:219
        64 headlines per call · HF API → local model → keyword fallback
        │
        ▼
STEP 4  bulk_save_articles()            news.py:681
        INSERT articles · UPSERT themes (auto-creates theme rows)
        │
        ▼
STEP 5  recalculate_all_themes()        trend_engine.py:145
        Bollinger bands on 14-day volume → HOT / COOL / NEUTRAL + z-score
```

**Key mechanic:** theme rows are created *automatically* in Step 4 by an `ON CONFLICT DO UPDATE` upsert. You never insert a theme manually — you add its keywords, and the theme appears the first time an article matches.

---

## Part 2 · Adding a theme

**All theme config now lives in one file: [`backend/app/theme_config.py`](backend/app/theme_config.py).**
Add one entry to the `THEMES` dict and every consumer — classifier, risk
fallbacks, backfill queries, and the frontend — picks it up automatically.

```python
THEMES = {
    "Global Energy Transition": {
        "label": "Energy Transition",          # short name for the UI
        "min_score": 3,                        # 3 ~= needs a title hit; default 2
        "keywords": [                          # REQUIRED. lowercase substrings.
            "renewable energy", "solar capacity", "wind power",
            "energy transition", "carbon price", "grid investment",
        ],
        # ── all optional below ──
        "geo_required": ["europe", "eu", "germany"],   # must contain >=1, else skipped
        "exempt_title": True,                          # skip the "needs a title keyword" rule
        "macro_indicators": ["policy", "investment", "capacity"],  # relevance gate
        "backfill_queries": ["renewable energy investment 2026"],
        "static_risks": [                              # AI-unavailable fallback
            {"implication": "...", "asset_class": "equities", "severity": "high"},
        ],
    },
}
```

Scoring: a keyword in the **title = 3 points**, in the **body = 1 point**.

### Apply it

```bash
docker compose restart backend
curl -X POST http://localhost:8000/api/news/rescore   # re-classify EXISTING articles
curl -X POST http://localhost:8000/api/news/ingest    # pull new ones
```

`/rescore` is the step people miss — it re-runs `classify_theme()` over every
stored article so a new theme retroactively claims what is already in the
database, and drops anything that now classifies as `"Other"`.

### What updates automatically

| Consumer | How it reads the config |
|---|---|
| Classifier (`news.py`) | imports the derived `THEME_*` views |
| Risk fallbacks (`risks.py`) | imports `STATIC_RISKS` |
| NewsAPI backfill | imports `BACKFILL_QUERIES` |
| Frontend keywords & search | fetches `GET /api/themes/config` |
| Frontend correlations | fetches `GET /api/themes/correlations` (computed from data) |

Only one thing still needs a manual touch: **`db/init.sql:48`**, the seed list —
and only for a *fresh* database. Existing databases create theme rows
automatically on first matching article.

---

## Part 3 · Deleting a theme

**Order matters.** Delete the data first and the theme reappears on the next ingest.

```bash
# 1. Delete its entry from THEMES in backend/app/theme_config.py
# 2. Restart so the classifier forgets it
docker compose restart backend
# 3. Remove the theme, its articles and its risk implications
curl -X DELETE "http://localhost:8000/api/news/theme/Global%20Energy%20Transition"
# 4. Recalculate trends for the remaining themes
curl -X POST http://localhost:8000/api/news/recalculate
```

⚠️ `DELETE /theme/{name}` is **destructive and irreversible** — it removes every
article assigned to that theme, not just the theme row. URL-encode spaces as
`%20` and `&` as `%26`.

---

## Part 4 · Ingesting news

| Method | Command | Notes |
|---|---|---|
| **Automatic** | — | Every `INGEST_INTERVAL_HOURS` (default 4). Set `0` to disable. |
| **Manual** | `curl -X POST http://localhost:8000/api/news/ingest` | Runs in background; returns immediately |
| **Manual + history** | `curl -X POST "http://localhost:8000/api/news/ingest?days_back=20"` | NewsAPI history, max 30 days |
| **Targeted backfill** | `curl -X POST "http://localhost:8000/api/news/backfill?days=30"` | Uses `BACKFILL_QUERIES`; takes 2–5 min |
| **Dashboard** | "Ingest News" button | Same as manual |
| **Re-score only** | `curl -X POST http://localhost:8000/api/news/rescore` | No fetching — re-classifies + re-scores what's stored |
| **Trends only** | `curl -X POST http://localhost:8000/api/news/recalculate` | Just re-runs Bollinger detection |

**If `ADMIN_API_KEY` is set** (production), add the header:
```bash
curl -X POST http://localhost:8000/api/news/ingest -H "X-Admin-Key: your-key"
```
It's unset locally, so these endpoints are open on your machine (a warning is logged).

**Watch it run:**
```bash
docker compose logs -f backend
```
You'll see `[Ingest] Step 1…` through `Step 5`, with counts at each stage. If `candidates` is far below `raw_fetched`, your filters are aggressive — usually `classify_theme` returning "Other".

---

## Part 5 · Changing each pipeline stage

### Sources — [news.py:21–115](backend/app/routers/news.py#L21)
Named lists: `RSS_FEEDS`, `REGIONAL_RSS_FEEDS`, `CRYPTO_RSS_FEEDS`, `CENTRAL_BANK_FEEDS`, `REGULATORY_FEEDS`, `REDDIT_SUBS`, `YOUTUBE_CHANNELS`.
```python
("Bank of Korea", "https://www.bok.or.kr/portal/rss/..."),
```
Add the domain to `SOURCE_WHITELIST_DOMAINS` too, or every article from it is silently dropped. Set its credibility in `SOURCE_TIER` ([news.py:118](backend/app/routers/news.py#L118)) — higher = ranked above others on the same day, and `>= 5` to be eligible for RAG chat context.

### Filtering — [news.py:321–500](backend/app/routers/news.py#L321)
- `SOURCE_WHITELIST_DOMAINS` / `SOURCE_BLACKLIST_DOMAINS` — domain gate
- `NON_MACRO_BLOCKLIST` — kills sports, biotech, celebrity, etc.
- `LIFESTYLE_BLOCKLIST` — off-topic publication signals
- Dedup threshold: `levenshtein_similarity(...) > 0.75` in `prepare_article`. Raise to `0.85` if legitimate articles are being dropped.

### Sentiment — [sentiment_engine.py](backend/app/sentiment_engine.py)
Three tiers, in order: HuggingFace API → local model (`FINBERT_LOCAL=true`) → weighted keyword scorer.
- Swap the model: `HF_API_URL` (line 33)
- Batch size: `BATCH_SIZE = 64` (line 230)
- Keyword weights: `BEARISH_WEIGHTED` / `BULLISH_WEIGHTED` in [news.py:140](backend/app/routers/news.py#L140)

### Trend detection — [trend_engine.py:33](backend/app/trend_engine.py#L33)
```python
WINDOW_DAYS = 14        # lookback window
HOT_THRESHOLD = 1.0     # std devs above mean to flag HOT  ← currently 1.0, not 2.0
COOL_THRESHOLD = -0.3   # std devs below mean to flag COOL
EWM_SPAN = 3            # smoothing span in days
```
⚠️ `HOT_THRESHOLD` was lowered from `2.0` to `1.0` for demo purposes. If you quote "Z-score > 2.0" anywhere, either raise this back or change the claim.

### AI layer
- **RAG chat** — [chat.py](backend/app/routers/chat.py): `SYSTEM_PROMPT` (line 35), `INVESTMENT_ADVICE_TRIGGERS` compliance gate (line 72), context size `.limit(8)` (line 111), model/temperature (line ~174)
- **Risk generation** — [risks.py](backend/app/routers/risks.py): prompt at line 68, model at line ~98

### Schema — [models.py](backend/app/models.py) + [db/init.sql](db/init.sql)
`Base.metadata.create_all()` creates missing tables on boot but **never alters existing ones**. To add a column: update `models.py`, then add an `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` to the migration block in [main.py:13](backend/app/main.py#L13).

---

## Part 6 · Common tasks

**"My new theme has zero articles"**
1. Check spelling matches exactly between `THEME_KEYWORDS` and any other dict
2. Lower `THEME_MIN_SCORES` to `1`
3. Check `THEME_GEO_REQUIRED` isn't over-filtering
4. Set `_DEBUG_PREPARE = True` ([news.py:634](backend/app/routers/news.py#L634)) and watch the logs for `THEME=Other` / `SOURCE BLOCKED`
5. Run `/rescore` — new keywords don't apply retroactively without it

**"Everything shows NEUTRAL"**
Bollinger needs history. With <3 non-zero days it falls back to raw-count ranking. Run `POST /api/news/backfill?days=30`, or lower `HOT_THRESHOLD`.

**"Too much noise"**
Raise `THEME_MIN_SCORES`, add terms to `NON_MACRO_BLOCKLIST`, tighten `SOURCE_WHITELIST_DOMAINS`, then `/rescore`.

**Reset everything**
```bash
docker compose down -v          # wipes the database volume
docker compose up --build       # init.sql re-seeds themes
curl -X POST http://localhost:8000/api/news/ingest
```

---

## Theme config is consolidated

Theme definitions used to be spread across seven places and had already drifted
(the frontend still named three retired themes). They now live **only** in
[`backend/app/theme_config.py`](backend/app/theme_config.py):

- `news.py` and `risks.py` import the derived views
- the frontend fetches `GET /api/themes/config` and `GET /api/themes/correlations`
- `backend/tests/test_theme_config.py` fails the build if a duplicate dict is
  reintroduced into a router

Correlations shown in the UI are **computed from real sentiment data** (Pearson r
on daily mean sentiment, minimum 7 overlapping days). Pairs without enough
history are omitted rather than shown with a misleading number.
