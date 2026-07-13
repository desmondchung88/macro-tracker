# MacroSight — Run Guide

Three services + a database, all orchestrated by Docker Compose:

| Service | Tech | Port | Role |
|---|---|---|---|
| `db` | Postgres 16 (pgvector image) | 5432 | shared store |
| `backend` | Python / FastAPI | 8000 | news ingestion, FinBERT sentiment, Bollinger trends, Groq RAG |
| `market-service` | Kotlin / Spring Boot | 8090 | live market-tick poller (`@Scheduled` 5s) + read API |
| `frontend` | Next.js 14 | 3000 | dashboard |

## 0. Prerequisites (one-time)

1. **Docker Desktop** installed **and running** (`docker ps` must not error).
2. `.env` in the repo root (copy `.env.example`) with at minimum:
   - `POSTGRES_USER / POSTGRES_PASSWORD / POSTGRES_DB` — any values, compose wires them everywhere
   - `GROQ_API_KEY` — free at console.groq.com (AI chat + risk generation)
   - `HUGGINGFACE_API_KEY` — free read token (FinBERT sentiment; omitting falls back to keyword scorer)
   - `NEWS_API_KEY` — newsapi.org (biggest article source; RSS/Reddit work without it)
   - `FINNHUB_TOKEN` — free at finnhub.io (live ticks; without it market-service runs but stores nothing)

> Local-native note: you do NOT need Python/Node/Java locally for the Docker
> path. (For reference: repo needs Python 3.12 for the backend and JDK 21 for
> market-service if run natively — the containers provide both.)

## 1. Start everything

```bash
cd "<repo root>"
docker compose up --build          # add -d for detached
```

First build takes ~3–6 min (Gradle downloads inside the market-service build).

## 2. Verify each layer (in order)

```bash
docker compose ps                               # all containers Up / healthy

# Database
docker compose exec db pg_isready               # accepting connections

# FastAPI backend
curl http://localhost:8000/health               # {"status":"ok","database":"connected",...}

# Spring Boot market-service
curl http://localhost:8090/actuator/health      # {"status":"UP"}

# Frontend → open http://localhost:3000
```

## 3. Get data flowing

```bash
# News pipeline (also runs automatically every INGEST_INTERVAL_HOURS, default 4h)
# If ADMIN_API_KEY is set in .env, add:  -H "X-Admin-Key: <your key>"
curl -X POST http://localhost:8000/api/news/ingest
# wait 30–60s, then:
curl http://localhost:8000/api/themes           # themes with hot/cool + Z-scores
curl "http://localhost:8000/api/articles/?limit=5"

# Market ticks — poller fires every 5s automatically; after ~10s:
curl http://localhost:8090/api/market/ticks/JPM/latest
docker compose logs -f market-service           # "Ingested N ticks across 5 symbols"

# AI chat (Groq RAG)
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"theme":"US Inflation","question":"What is driving inflation this week?","history":[]}'
```

## 4. Run the test suite

```bash
cd backend
python -m venv .venv && .venv/Scripts/activate      # Windows
pip install -r requirements-dev.txt
pytest tests/ -v                                     # 42 tests, ~2s, no network/DB needed
```

See [backend/tests/TESTING.md](backend/tests/TESTING.md) for full coverage docs.

## 5. Stop / reset

```bash
docker compose down        # stop, keep DB data
docker compose down -v     # stop AND wipe the database volume
docker compose logs -f backend        # tail any one service
docker compose up --build backend     # rebuild just one service
```

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `docker compose` errors about pipe/daemon | Docker Desktop isn't running — start it first |
| `variable is not set: FINNHUB_TOKEN` warning | Add the key to `.env`; harmless otherwise (no ticks) |
| `market-service` 404 on `/ticks/{sym}/latest` | Poller hasn't stored anything: missing/invalid token, market closed, or rate-limited — check `docker compose logs market-service` |
| Frontend loads but panels empty | Run the manual ingest (step 3) and wait; check backend logs |
| CORS errors in browser console | Frontend must be on `http://localhost:3000`; backend CORS currently allows all origins locally |
| Chat returns "AI analyst temporarily unavailable" | Groq returned non-200 — usually bad `GROQ_API_KEY` or rate limit |
| First `market-service` build very slow | Gradle dependency download; cached afterwards |
