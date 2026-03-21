from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import Optional
from datetime import datetime, timezone, timedelta
from app.database import get_db
from app.models import Article

router = APIRouter()

@router.get("/")
def get_articles(
    theme: Optional[str] = Query(None),
    limit: int = Query(50, le=500),
    offset: int = Query(0),
    days: Optional[int] = Query(14, description="Only return articles from last N days. Pass 0 for all history."),
    db: Session = Depends(get_db)
):
    """
    Fetch articles with optional theme filter and recency window.

    - days=14 (default): News Feed shows last 14 days — clean, relevant
    - days=0: Load full history — for correlation engine and deep research
    - days=30: Extended view — useful for trend analysis

    Articles are kept forever in the database (historical data = moat).
    The days parameter is a UI filter only, not a deletion.
    """
    query = db.query(Article)

    if theme:
        query = query.filter(Article.theme == theme)

    # UI-layer recency filter — does NOT delete data, just scopes the view
    if days and days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        query = query.filter(Article.published_at >= cutoff)

    # Sort by date first, then source credibility tier as tiebreaker
    # Most recent articles appear at top — within the same day, Reuters beats Reddit
    articles = query.order_by(
        desc(Article.published_at),
        desc(Article.source_tier)
    ).offset(offset).limit(limit).all()

    total = query.count()
    return {"articles": articles, "total": total}


@router.get("/history/{theme}")
def get_theme_history(
    theme: str,
    days: int = Query(90, description="Days of history to return"),
    db: Session = Depends(get_db)
):
    """
    Returns full article history for a theme — used by correlation engine.
    No recency filter — returns everything to maximise correlation accuracy.
    The longer MacroSight runs, the more meaningful these correlations become.
    """
    query = db.query(Article).filter(Article.theme == theme)

    if days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        query = query.filter(Article.published_at >= cutoff)

    articles = query.order_by(desc(Article.published_at)).all()
    return {"articles": articles, "total": len(articles), "days": days}


@router.get("/{article_id}")
def get_article(article_id: int, db: Session = Depends(get_db)):
    return db.query(Article).filter(Article.id == article_id).first()
