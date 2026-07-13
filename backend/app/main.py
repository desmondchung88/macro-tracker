from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.database import engine, Base, SessionLocal
from app.routers import articles, themes, risks, news, health, chat
import asyncio
import os

Base.metadata.create_all(bind=engine)

# Safe migration — add new columns to existing DB without wiping data
from sqlalchemy import text
try:
    with engine.connect() as conn:
        conn.execute(text("ALTER TABLE risk_implications ADD COLUMN IF NOT EXISTS sources_json TEXT DEFAULT '[]'"))
        conn.execute(text("ALTER TABLE risk_implications ADD COLUMN IF NOT EXISTS confidence FLOAT DEFAULT 0.0"))
        conn.execute(text("ALTER TABLE articles ADD COLUMN IF NOT EXISTS source_tier INTEGER DEFAULT 5"))
        conn.commit()
except Exception as _e:
    print(f"Migration note: {_e}")

# ── Auto-scheduler ────────────────────────────────────────────────────────────
# Ingests news automatically every INGEST_INTERVAL_HOURS (default: 4).
# Runs 6 times per day — ensures daily data exists for every theme
# so the Bollinger Band and Pearson correlation calculations have
# continuous time series without gaps.
# Set INGEST_INTERVAL_HOURS=0 in your .env to disable.
INGEST_INTERVAL_HOURS = int(os.getenv("INGEST_INTERVAL_HOURS", "4"))

async def auto_ingest_loop():
    """Background loop: ingest news every INGEST_INTERVAL_HOURS hours.
    
    This fills the data gaps that break the Pearson correlation network.
    Without regular ingestion, days with no articles produce null values
    in the sentiment time series, making correlation calculations unreliable.
    With 4-hour intervals, every day gets at least 4-6 data points.
    """
    if INGEST_INTERVAL_HOURS <= 0:
        print("[Scheduler] Auto-ingestion disabled (INGEST_INTERVAL_HOURS=0)")
        return

    print(f"[Scheduler] Auto-ingestion enabled — running every {INGEST_INTERVAL_HOURS}h")

    # Initial ingest on startup after a short delay (let DB settle first)
    await asyncio.sleep(15)
    print("[Scheduler] Running initial startup ingest...")
    try:
        db = SessionLocal()
        from app.routers.news import fetch_and_store_news
        result = await fetch_and_store_news(db)
        print(f"[Scheduler] Startup ingest complete: {result}")
    except Exception as e:
        print(f"[Scheduler] Startup ingest error: {e}")
    finally:
        db.close()

    # Regular interval loop
    while True:
        await asyncio.sleep(INGEST_INTERVAL_HOURS * 3600)
        print(f"[Scheduler] Triggering scheduled ingest...")
        try:
            db = SessionLocal()
            from app.routers.news import fetch_and_store_news
            result = await fetch_and_store_news(db)
            print(f"[Scheduler] Scheduled ingest complete: {result}")
        except Exception as e:
            print(f"[Scheduler] Ingest error: {e}")
        finally:
            db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Recalculate trends on startup with existing data
    try:
        db = SessionLocal()
        from app.trend_engine import recalculate_all_themes
        recalculate_all_themes(db)
        db.close()
        print("[Startup] Trend recalculation complete")
    except Exception as e:
        print(f"[Startup] Trend recalculation skipped: {e}")

    # Start the background scheduler
    scheduler_task = asyncio.create_task(auto_ingest_loop())
    print("[Startup] Background scheduler started")

    yield

    # Clean shutdown
    scheduler_task.cancel()
    try:
        await scheduler_task
    except asyncio.CancelledError:
        pass
    print("[Shutdown] Scheduler stopped cleanly")


app = FastAPI(
    title="MacroSight API",
    description="AI-powered macroeconomic news tracker for asset managers — Know what moves markets before they move.",
    version="2.0.0",
    lifespan=lifespan,
)

# CORS_ORIGINS: comma-separated list, e.g.
#   CORS_ORIGINS=https://macrosight.vercel.app,https://staging.macrosight.app
# Falls back to localhost dev origins when unset. The old wildcard+credentials
# combo is spec-illegal (browsers reject it) — never reintroduce it.
_cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins or ["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_origin_regex=r"https://.*\.vercel\.app",  # Vercel preview deployments
    allow_credentials=False,  # no cookie/session auth — admin key travels in a header
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(articles.router, prefix="/api/articles", tags=["Articles"])
app.include_router(themes.router,   prefix="/api/themes",   tags=["Themes"])
app.include_router(risks.router,    prefix="/api/risks",    tags=["Risk Implications"])
app.include_router(news.router,     prefix="/api/news",     tags=["News Ingestion"])
app.include_router(chat.router,     prefix="/api",          tags=["AI Chat"])

@app.get("/")
def root():
    return {
        "message": "MacroSight API — Know what moves markets before they move.",
        "docs": "/docs",
        "scheduler": f"Auto-ingesting every {INGEST_INTERVAL_HOURS}h",
    }
