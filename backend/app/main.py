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
# Ingests news automatically every INGEST_INTERVAL_HOURS (default: 6).
# Set INGEST_INTERVAL_HOURS=0 in your .env to disable auto-ingestion.
INGEST_INTERVAL_HOURS = int(os.getenv("INGEST_INTERVAL_HOURS", "6"))

async def auto_ingest_loop():
    """Background loop: ingest news every INGEST_INTERVAL_HOURS hours."""
    if INGEST_INTERVAL_HOURS <= 0:
        print("[Scheduler] Auto-ingestion disabled (INGEST_INTERVAL_HOURS=0)")
        return
    print(f"[Scheduler] Auto-ingestion enabled — running every {INGEST_INTERVAL_HOURS}h")
    while True:
        await asyncio.sleep(INGEST_INTERVAL_HOURS * 3600)
        print(f"[Scheduler] Triggering scheduled ingest...")
        try:
            db = SessionLocal()
            from app.routers.news import fetch_and_store_news
            result = await fetch_and_store_news(db)
            print(f"[Scheduler] Ingest complete: {result}")
        except Exception as e:
            print(f"[Scheduler] Ingest error: {e}")
        finally:
            db.close()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Recalculate trends on startup
    try:
        db = SessionLocal()
        from app.trend_engine import recalculate_all_themes
        recalculate_all_themes(db)
        db.close()
    except Exception as e:
        print(f"Startup trend recalculation skipped: {e}")

    # Start the background scheduler
    scheduler_task = asyncio.create_task(auto_ingest_loop())

    yield

    # Clean shutdown
    scheduler_task.cancel()
    try:
        await scheduler_task
    except asyncio.CancelledError:
        pass

app = FastAPI(
    title="Macro Economics Tracker API",
    description="AI-powered macroeconomic news tracker for asset managers",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(articles.router, prefix="/api/articles", tags=["Articles"])
app.include_router(themes.router, prefix="/api/themes", tags=["Themes"])
app.include_router(risks.router, prefix="/api/risks", tags=["Risk Implications"])
app.include_router(news.router, prefix="/api/news", tags=["News Ingestion"])
app.include_router(chat.router, prefix="/api", tags=["AI Chat"])

@app.get("/")
def root():
    return {"message": "Macro Economics Tracker API", "docs": "/docs"}

# Injected migration placeholder — handled in startup block above
