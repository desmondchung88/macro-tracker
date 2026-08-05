# MacroSight

AI-driven macro-theme intelligence for institutional investors.

MacroSight ingests macro news from 7 source families, scores every headline with a finance-specific NLP model, detects which themes are statistically anomalous, and generates risk implications with traceable citations.

---

## Architecture

Three services sharing one PostgreSQL database:

| Service | Stack | Port | Role |
|---|---|---|---|
| `backend` | Python · FastAPI | 8000 | News ingestion, FinBERT sentiment, trend detection, RAG chat |
| `market-service` | Kotlin · Spring Boot | 8090 | Live market-quote poller (`@Scheduled`, 5s) + read API |
| `frontend` | Next.js 14 · React | 3000 | Dashboard |
| `db` | PostgreSQL 16 | 5432 | Shared store |

**Pipeline:** sources → async ingestion → batched FinBERT scoring → PostgreSQL → Bollinger-band theme detection → dashboard / API

---

## Quick start

**Prerequisites:** Docker Desktop (running)

```bash
git clone https://github.com/desmondchung88/macro-tracker.git
cd macro-tracker
cp .env.example .env      # then add your API keys
docker compose up --build
```

First build takes 3–6 minutes. Then open **http://localhost:3000**.

### Verify

```bash
curl http://localhost:8000/health            # backend + database
curl http://localhost:8090/actuator/health   # market-service
```

### Load data

```bash
curl -X POST http://localhost:8000/api/news/ingest
```

Wait 30–60s, then refresh the dashboard. Ingestion also runs automatically every 4 hours.

See [RUNBOOK.md](RUNBOOK.md) for the full guide and troubleshooting.

---

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | Yes | Database credentials |
| `GROQ_API_KEY` | Yes | AI chat + risk generation ([console.groq.com](https://console.groq.com)) |
| `HUGGINGFACE_API_KEY` | Recommended | FinBERT sentiment; falls back to keyword scorer if unset |
| `NEWS_API_KEY` | Recommended | Largest article source; RSS still works without it |
| `FINNHUB_TOKEN` | Optional | Live market ticks ([finnhub.io](https://finnhub.io)) |
| `YOUTUBE_API_KEY` | Optional | Video source |
| `ADMIN_API_KEY` | Production | Protects destructive endpoints via `X-Admin-Key` header |
| `CORS_ORIGINS` | Production | Comma-separated allowed browser origins |

---

## API

```
GET  /health                             Service + database status
GET  /api/themes                         Themes ranked by trend score (z-score)
GET  /api/themes/{name}/timeline         Daily article count + sentiment
GET  /api/articles/?theme=&limit=&days=  Article feed
POST /api/chat                           RAG chat, grounded in ingested articles
POST /api/risks/{theme_id}/generate      AI risk implications with citations
POST /api/news/ingest                    Trigger ingestion (admin-protected)

GET  /api/market/symbols                 Tracked symbols
GET  /api/market/ticks/{symbol}/latest   Latest quote
GET  /api/market/ticks/{symbol}?limit=   Recent history
```

---

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest tests/ -v
```

49 tests covering the Groq chat endpoint (compliance gate, RAG context, prompt contract, failure handling) and the admin guard. No network or database required — see [backend/tests/TESTING.md](backend/tests/TESTING.md).

---

## How it works

**FinBERT sentiment** — ProsusAI/finbert, a BERT model fine-tuned on financial news. Score = P(positive) − P(negative), bounded −1 to +1. Batched at 64 headlines per call. Falls back to a weighted keyword scorer if the API is unavailable.

**Bollinger-band theme detection** — 14-day exponentially-weighted moving average of article volume per theme. A theme is HOT when today's volume breaks one standard deviation above its own baseline, so niche themes aren't penalised against busy ones.

**Grounded RAG** — chat answers are constrained to ingested articles and cite their sources. A deterministic keyword gate blocks investment-advice questions before the model sees them, and a post-generation scrubber removes any price targets that slip through.

**Deduplication** — exact URL match, exact title match, then Levenshtein similarity at 85% to catch near-duplicate headlines across sources.

---

## Project structure

```
backend/          FastAPI service
  app/
    routers/      API endpoints (news, themes, articles, risks, chat)
    sentiment_engine.py    FinBERT scoring, 3-tier fallback
    trend_engine.py        Bollinger-band anomaly detection
  tests/          49 hermetic unit tests
market-service/   Kotlin/Spring Boot market-data poller
frontend/         Next.js dashboard
db/init.sql       Schema + indexes
```

---

## Regulatory note

MacroSight is an **information and research platform**. It does not provide financial advice, personalised recommendations or suitability assessments, and is not a licensed financial adviser under the MAS Financial Advisers Act.
