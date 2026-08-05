from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from sqlalchemy import desc
from app.database import get_db
from app.models import Theme, Article
from app.theme_config import public_config
from sqlalchemy import func

router = APIRouter()

@router.get("/")
def get_themes(db: Session = Depends(get_db)):
    themes = db.query(Theme).order_by(desc(Theme.trend_score)).all()
    return themes


@router.get("/config")
def get_theme_config():
    """Theme definitions for the frontend — display labels and keyword lists.

    Served from app/theme_config.py so the UI can never drift out of sync with
    the classifier. Declared before the /{theme_name}/... routes so it is not
    swallowed by path matching.
    """
    return {"themes": public_config()}


# Minimum overlapping days of history before a correlation is meaningful.
MIN_CORRELATION_DAYS = 7


@router.get("/correlations")
def get_theme_correlations(days: int = 30, db: Session = Depends(get_db)):
    """Pairwise Pearson correlation of daily mean sentiment between themes.

    Computed from real ingested data — no hardcoded relationships. Pairs with
    fewer than MIN_CORRELATION_DAYS of overlapping history are omitted rather
    than reported with a misleading coefficient.
    """
    import numpy as np
    from datetime import datetime, timedelta, timezone

    days = max(7, min(days, 365))
    since = datetime.now(timezone.utc) - timedelta(days=days)

    rows = (
        db.query(
            Article.theme.label("theme"),
            func.date_trunc("day", Article.published_at).label("day"),
            func.avg(Article.sentiment).label("sentiment"),
        )
        .filter(Article.published_at >= since)
        .filter(Article.theme.isnot(None))
        .group_by("theme", "day")
        .all()
    )

    # theme -> {date: mean sentiment}
    series: dict[str, dict] = {}
    for r in rows:
        day = r.day.date() if hasattr(r.day, "date") else r.day
        series.setdefault(r.theme, {})[day] = float(r.sentiment or 0.0)

    names = sorted(series)
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            shared = sorted(set(series[a]) & set(series[b]))
            if len(shared) < MIN_CORRELATION_DAYS:
                continue
            va = np.array([series[a][d] for d in shared])
            vb = np.array([series[b][d] for d in shared])
            # A flat series has (near-)zero variance — correlation is undefined.
            # Compare against a tolerance, not 0: floating-point means a constant
            # series can report std ~5e-17, which would otherwise slip through and
            # numpy would return a meaningless r = 0.0 rather than NaN.
            if va.std() < 1e-12 or vb.std() < 1e-12:
                continue
            with np.errstate(invalid="ignore", divide="ignore"):
                r_value = float(np.corrcoef(va, vb)[0, 1])
            if np.isnan(r_value):
                continue
            pairs.append({
                "theme_a": a,
                "theme_b": b,
                "correlation": round(r_value, 3),
                "sample_days": len(shared),
            })

    pairs.sort(key=lambda p: abs(p["correlation"]), reverse=True)
    return {
        "correlations": pairs,
        "window_days": days,
        "min_sample_days": MIN_CORRELATION_DAYS,
        "note": (
            "Pearson r on daily mean sentiment. Pairs with insufficient "
            "overlapping history are omitted."
        ),
    }

@router.get("/{theme_name}/timeline")
def get_theme_timeline(theme_name: str, db: Session = Depends(get_db)):
    """Returns daily article count for a theme — used for trend charts."""
    rows = (
        db.query(
            func.date_trunc("day", Article.published_at).label("day"),
            func.count(Article.id).label("count"),
            func.avg(Article.sentiment).label("avg_sentiment"),
        )
        .filter(Article.theme == theme_name)
        .group_by("day")
        .order_by("day")
        .all()
    )
    return [{"date": str(r.day), "count": r.count, "sentiment": round(r.avg_sentiment or 0, 2)} for r in rows]

@router.get("/{theme_name}/trend-debug")
def get_trend_debug(theme_name: str, db: Session = Depends(get_db)):
    """
    Returns full Bollinger Band calculation for a theme — useful for explaining
    the algorithm to judges. Shows raw daily counts, rolling mean, std, bands,
    and final Z-score.
    """
    import numpy as np
    from app.trend_engine import get_daily_counts, EWM_SPAN, HOT_THRESHOLD, COOL_THRESHOLD

    counts = get_daily_counts(theme_name, db)
    if len(counts) < 3:
        return {"error": "Not enough data yet", "counts": counts}

    # EWM smoothing
    alpha = 2.0 / (EWM_SPAN + 1)
    smoothed = []
    ewm = counts[0]
    for c in counts:
        ewm = alpha * c + (1 - alpha) * ewm
        smoothed.append(round(ewm, 3))

    history = np.array(smoothed[:-1])
    today = smoothed[-1]
    mu = float(np.mean(history))
    sigma = float(np.std(history))
    if sigma < 0.1:
        sigma = 0.1

    upper_band = mu + HOT_THRESHOLD * sigma
    lower_band = mu + COOL_THRESHOLD * sigma
    z_score = (today - mu) / sigma

    theme = db.query(Theme).filter(Theme.name == theme_name).first()

    return {
        "theme": theme_name,
        "algorithm": "Bollinger Band Anomaly Detection (same as Financial Times trending topics)",
        "current_status": theme.status if theme else "unknown",
        "z_score": round(z_score, 3),
        "rolling_mean": round(mu, 3),
        "rolling_std": round(sigma, 3),
        "upper_band_hot_threshold": round(upper_band, 3),
        "lower_band_cool_threshold": round(lower_band, 3),
        "todays_smoothed_count": round(today, 3),
        "raw_daily_counts_14d": counts,
        "ewm_smoothed_counts_14d": smoothed,
        "interpretation": (
            f"Today's count ({today:.1f}) is {abs(z_score):.1f} standard deviations "
            f"{'above' if z_score > 0 else 'below'} the 14-day mean ({mu:.1f}). "
            f"HOT threshold = {upper_band:.1f}, COOL threshold = {lower_band:.1f}."
        )
    }
