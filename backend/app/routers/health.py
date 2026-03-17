from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.database import get_db
from app.sentiment_engine import get_sentiment_method

router = APIRouter()

@router.get("/health", tags=["Health"])
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        return {
            "status": "ok",
            "database": "connected",
            "sentiment_engine": get_sentiment_method(),
        }
    except Exception as e:
        return {"status": "error", "database": str(e)}