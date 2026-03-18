# 📡 Macro Economics Tracker
> AI-powered macro news intelligence for asset managers

## Hackathon Submission Summary

Macro Economics Tracker is an automated data pipeline and real-time dashboard that aggregates news from 7 source types, classifies articles into macro themes, detects sentiment shifts, and generates AI-powered risk implications — giving asset managers early warning signals before themes move markets.

Bloomberg Terminal costs $24,000 per year per seat. This runs entirely on free-tier APIs.

## How it solves the problem statement

Asset managers manually scan fragmented platforms, often missing critical shifts before they move markets. Our tracker automates this end-to-end:

**Intelligent Ingestion** — Aggregates live data from Reuters, Fed, ECB, SEC, Reddit, and more using Levenshtein fuzzy deduplication (85% threshold) and strict institutional whitelists to eliminate noise.

**Smart Classification** — Categorises themes using geographic NLP constraints and scores sentiment with FinBERT (ProsusAI/finbert), a BERT model fine-tuned on financial news, with a keyword scorer fallback for resilience.

**Identifies HOT/COOL Themes** — Applies Bollinger Band anomaly detection on 14-day rolling article volumes to instantly flag trend breakouts — same method as the Financial Times.

**Proposes Risk Implications** — Integrates Groq AI (Llama 3.1) to generate actionable, asset-class specific risk profiles with full source citations.

**Surfaces Correlations** — Computes Pearson correlation coefficients across all theme pairs from 14-day sentiment series and renders an interactive network graph showing how macro themes move together.

**Conversational AI Analyst** — A RAG-powered Deep Dive chat lets analysts ask questions about any theme. Answers are grounded exclusively in ingested articles, with cited sources for every response.

---

## ✨ Key Features

| Feature | Detail |
|---|---|
| 🔴 HOT / COOL theme detection | Bollinger Band anomaly detection — same method as FT trending topics |
| 🧠 FinBERT sentiment | ProsusAI/finbert neural network via HuggingFace API — not keyword matching |
| ⏱️ Recency-weighted sentiment | Recent articles count more — today's news weighted 10× vs 8-day-old articles |
| 📊 14-day timeline | Article volume bar chart + daily sentiment trend line per theme |
| 🔗 Correlation network graph | Pearson r computed from 14-day sentiment series — interactive node graph + matrix |
| 💬 Deep Dive AI chat | RAG-powered chat — Groq answers grounded in your ingested articles, with citations |
| ⚖️ Source quality tiers | 40+ whitelisted institutional domains; tabloids and state media explicitly blocked |
| 🌍 Geographic NLP filter | European Energy Crisis requires European geo-terms — LA gas prices filtered out |
| 🔁 Fuzzy deduplication | Levenshtein similarity catches near-duplicate headlines globally across all themes |
| 📎 AI citation traceability | Every risk card and chat answer cites the exact headlines that triggered it |

---

## 🚀 Quick Start

### Prerequisites
- Docker Desktop installed and running
- Git

### 1. Clone the repo
```bash
git clone https://github.com/desmondchung88/macro-tracker.git
cd macro-tracker
```

### 2. Add your API keys
```bash
cp .env.example .env
```

Edit `.env` and fill in:
```
NEWS_API_KEY=            # https://newsapi.org (free tier)
GROQ_API_KEY=            # https://console.groq.com (free — 14,400 req/day)
HUGGINGFACE_API_KEY=     # https://huggingface.co/settings/tokens (free — enables FinBERT)
YOUTUBE_API_KEY=         # optional
GNEWS_API_KEY=           # optional
```

> **HuggingFace token settings:** Create a Fine-grained token → enable **"Make calls to Inference Providers"** only.

### 3. Start everything
```bash
docker compose up --build
```

> ⚠️ First build takes **10–15 minutes** — Docker downloads Python, PyTorch CPU, and all dependencies. Subsequent starts take under 30 seconds as layers are cached.

### 4. Run the database migration
```bash
docker compose exec -T db psql -U macro_user -d macro_tracker -c "ALTER TABLE articles ADD COLUMN IF NOT EXISTS source_tier INTEGER DEFAULT 5;"
```

### 5. Visit the dashboard
```
http://localhost:3000
```

### 6. Ingest live news
Click **Ingest News** in the header → wait ~10 seconds → articles populate across all 5 themes.

### 7. Rescore articles with FinBERT
```bash
curl -X POST http://localhost:8000/api/news/rescore
```
Run this after every ingest to ensure FinBERT scores all articles with the latest sentiment model.

### 8. Generate AI risk analysis
Click any theme → click **✨ Generate** in the Risk panel → Groq AI produces 4 risk cards with source citations.

---

## 🗺️ Dashboard Features

| Tab | What it shows |
|---|---|
| **News Feed** | Articles sorted by source credibility tier, then recency. Sentiment badge per article. |
| **14-Day History** | Article volume bar chart (HOT/elevated/normal) + daily sentiment trend line |
| **Correlation Network** | Interactive Pearson r graph — click nodes to explore themes, hover edges for scores |
| **Deep Dive AI** | RAG chat — ask any question, AI answers using only your ingested articles |

### Verifying FinBERT is Active
Visit `http://localhost:8000/health`:
```json
{
  "status": "ok",
  "database": "connected",
  "sentiment_engine": "FinBERT (ProsusAI/finbert) via HuggingFace Inference API"
}
```
The **🧠 FinBERT Active** badge also appears in the top header of the dashboard.

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────┐
│  Browser → Next.js 14 (port 3000)               │
│                   ↓                             │
│  FastAPI Backend (port 8000)                    │
│    ├── /api/themes    — Bollinger Band trends   │
│    ├── /api/articles  — filtered news feed      │
│    ├── /api/risks     — Groq AI risk cards      │
│    ├── /api/news      — 7-source ingestion      │
│    └── /api/chat      — RAG Deep Dive AI        │
│                   ↓                             │
│  PostgreSQL 16 + pgvector (port 5432)           │
│  Redis (port 6379)                              │
└─────────────────────────────────────────────────┘
```

## 🔧 Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 14, Tailwind CSS, Recharts, D3 SVG |
| Backend | FastAPI (Python), SQLAlchemy |
| Database | PostgreSQL 16 + pgvector |
| AI — Sentiment | FinBERT (ProsusAI/finbert) via HuggingFace Inference API |
| AI — Risk & Chat | Groq API — Llama 3.1 8B Instant |
| RAG | Article context injected into Groq prompt — grounded answers only |
| Trend Detection | Bollinger Band anomaly detection + EWM smoothing |
| Correlation | Pearson r coefficient on 14-day daily sentiment series |
| Deduplication | Levenshtein fuzzy similarity (85% threshold, global scope) |
| Infrastructure | Docker Compose (4 containers) |
| Data Sources | NewsAPI, RSS feeds, Central Banks, SEC/CFTC/BIS/IMF, Reddit, YouTube, GNews |

---

## 📋 API Reference

Interactive Swagger docs at **http://localhost:8000/docs**

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | System health check + active sentiment engine |
| GET | `/api/themes/` | All themes with HOT/COOL/NEUTRAL status |
| GET | `/api/themes/{name}/timeline` | 14-day daily article counts + sentiment |
| GET | `/api/themes/{name}/trend-debug` | Full Bollinger Band calculation breakdown |
| GET | `/api/articles/?theme=X&limit=200` | Filtered article feed sorted by credibility |
| POST | `/api/risks/{id}/generate` | Generate AI risk implications via Groq |
| POST | `/api/news/ingest` | Trigger live 7-source ingestion |
| POST | `/api/news/rescore` | Re-classify + re-score all existing articles with FinBERT |
| POST | `/api/chat` | RAG Deep Dive AI — answer grounded in theme articles |

---

## 🛠️ Troubleshooting

**Frontend not loading** — check Docker Desktop, all 4 containers should show green. Run `docker compose logs frontend --tail=50` to debug.

**Articles not saving after ingest** — run the database migration in step 4 above.

**Sentiment showing Neutral for everything** — run `curl -X POST http://localhost:8000/api/news/rescore` to re-score all articles with FinBERT.

**`git push` rejected** — run:
```bash
git stash
git pull origin main --rebase
git stash pop
git push origin main
```

**Docker build fails on torch** — ensure `torch` is NOT in `requirements.txt`. It is installed separately in the Dockerfile via the PyTorch CPU index URL.

---

## 🛑 Stopping

```bash
docker compose down          # stop containers, preserve data
docker compose down -v       # stop + wipe database
```

## Daily Usage (after first setup)

```bash
docker compose up -d         # start in background
# visit http://localhost:3000
docker compose down          # stop when done
```
