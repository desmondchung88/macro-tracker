import os, json, httpx
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import RiskImplication, Theme, Article
from app.theme_config import STATIC_RISKS
from app.ai_config import (
    GROQ_MODEL, GROQ_API_URL, GROQ_TEMPERATURE,
    RISK_MAX_TOKENS, GROQ_TIMEOUT_SECONDS,
)

router = APIRouter()

# STATIC_RISKS now lives in app/theme_config.py — the single source of truth

async def generate_with_groq(theme_name: str, status: str, trend_score: float, articles: list) -> list:
    """Call Groq API (free tier) with live article headlines to generate dynamic risk implications."""
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return []

    headlines = "\n".join([
        f"- [{a.source or 'Unknown'}] {a.title} (sentiment: {'+' if a.sentiment > 0 else ''}{a.sentiment:.2f})"
        for a in articles[:10]
    ])

    avg_sentiment = sum(a.sentiment for a in articles) / len(articles) if articles else 0
    sentiment_label = "bearish" if avg_sentiment < -0.2 else "bullish" if avg_sentiment > 0.2 else "neutral"

    # Build numbered headline list so AI can cite by index
    numbered_headlines = "\n".join([
        f"[{i+1}] [{a.source or 'Unknown'}] {a.title} (sentiment: {'+' if a.sentiment > 0 else ''}{a.sentiment:.2f}) | URL: {a.url or 'n/a'}"
        for i, a in enumerate(articles[:10])
    ])

    prompt = f"""You are a senior macro strategist at a top asset management firm.
Analyse the following live news headlines about "{theme_name}" and propose exactly 4 risk implications for asset managers.

THEME STATUS: {status.upper()} (Z-score: {trend_score:.2f})
AVERAGE SENTIMENT: {sentiment_label} ({avg_sentiment:.2f})
ARTICLE COUNT: {len(articles)}

LATEST HEADLINES (cite by number):
{numbered_headlines}

Return a JSON array of exactly 4 objects. Each object must have:
- "implication": a specific, actionable 1-2 sentence risk statement grounded in the headlines above
- "asset_class": one of "equities", "fx", "rates", "credit"
- "severity": one of "high", "medium", "low"
- "cited_indices": array of headline numbers (e.g. [1, 3]) that directly support this implication
- "confidence": a float 0.0-1.0 reflecting how strongly the headlines support this implication

Cover all 4 asset classes (one each). Be specific — reference actual events from the headlines.
Return ONLY the JSON array, no other text, no markdown fences."""

    print(f"[Groq] Calling API for theme: {theme_name} (model={GROQ_MODEL})")
    async with httpx.AsyncClient() as client:
        response = await client.post(
            GROQ_API_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": GROQ_MODEL,
                "max_tokens": RISK_MAX_TOKENS,
                "temperature": GROQ_TEMPERATURE,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=GROQ_TIMEOUT_SECONDS,
        )

    print(f"[Groq] Response status: {response.status_code}")
    if response.status_code != 200:
        # 404 model_not_found means GROQ_MODEL was retired — see app/ai_config.py
        print(f"[Groq] Error (model={GROQ_MODEL}): {response.text[:300]}")
        return []

    raw = (response.json()["choices"][0]["message"].get("content") or "").strip()
    if not raw:
        # A reasoning model can spend the whole budget on its `reasoning` field
        print(f"[Groq] Empty content (model={GROQ_MODEL}) — falling back to static risks")
        return []
    print(f"[Groq] Raw response: {raw[:200]}")

    # Strip markdown fences if present
    if "```" in raw:
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]

    implications = json.loads(raw.strip())

    valid = []
    for item in implications:
        if all(k in item for k in ("implication", "asset_class", "severity")):
            item["asset_class"] = item["asset_class"].lower()
            item["severity"]    = item["severity"].lower()
            if item["severity"] not in ("high", "medium", "low"):
                item["severity"] = "medium"

            # Resolve cited indices to actual article objects
            cited = []
            for idx in item.get("cited_indices", []):
                if isinstance(idx, int) and 1 <= idx <= len(articles):
                    a = articles[idx - 1]
                    clean_source = (a.source or "")
                    if "] " in clean_source:
                        clean_source = clean_source.split("] ", 1)[-1]
                    cited.append({
                        "title":  a.title,
                        "url":    a.url or "",
                        "source": clean_source,
                    })
            item["sources"]    = cited
            item["confidence"] = float(item.get("confidence", 0.7))
            valid.append(item)

    return valid[:4]

@router.get("/")
def get_all_risks(db: Session = Depends(get_db)):
    return db.query(RiskImplication).all()

@router.get("/{theme_id}")
def get_risks_for_theme(theme_id: int, db: Session = Depends(get_db)):
    return db.query(RiskImplication).filter(RiskImplication.theme_id == theme_id).all()

@router.post("/{theme_id}/generate")
async def generate_risk_implications(theme_id: int, db: Session = Depends(get_db)):
    """
    Generate risk implications for a theme.
    - If ANTHROPIC_API_KEY is set: uses Claude to analyse live article headlines
    - Fallback: returns curated static implications
    """
    theme = db.query(Theme).filter(Theme.id == theme_id).first()
    if not theme:
        return {"error": "Theme not found"}

    # Fetch the 10 most recent articles for this theme
    recent_articles = (
        db.query(Article)
        .filter(Article.theme == theme.name)
        .order_by(Article.published_at.desc())
        .limit(10)
        .all()
    )

    implications = []
    source = "static"

    # Try Anthropic API first if key is available and we have articles
    if os.getenv("GROQ_API_KEY") and recent_articles:
        try:
            implications = await generate_with_groq(
                theme_name=theme.name,
                status=theme.status or "neutral",
                trend_score=theme.trend_score or 0,
                articles=recent_articles,
            )
            if implications:
                source = "groq-ai"
        except Exception as e:
            print(f"[Groq] Generation failed, falling back to static: {e}")

    # Fallback to static if AI failed or no key
    if not implications:
        implications = STATIC_RISKS.get(theme.name, [
            {"implication": "Monitor developments in this theme closely for cross-asset spillover effects.", "asset_class": "general", "severity": "medium"},
        ])

    # Clear old risks and save new ones
    db.query(RiskImplication).filter(RiskImplication.theme_id == theme_id).delete()
    saved = []
    for item in implications:
        risk = RiskImplication(
            theme_id=theme_id,
            implication=item["implication"],
            asset_class=item["asset_class"],
            severity=item["severity"],
            sources_json=json.dumps(item.get("sources", [])),
            confidence=item.get("confidence", 0.0),
        )
        db.add(risk)
        saved.append(item)

    db.commit()
    return {"generated": len(saved), "source": source, "implications": saved}
