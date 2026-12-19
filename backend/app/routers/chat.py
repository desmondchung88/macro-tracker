"""
chat.py — RAG-powered "Deep Dive" chat for macro themes.

Given a theme and a user question, fetches the 8 most recent articles
as context and sends them to Groq Llama 3.1 to generate a grounded answer.
Every response cites which articles it used.

MAS FAA Compliance: This tool provides factual news synthesis only.
It does not constitute financial advice under the MAS Financial Advisers Act.
"""
import os, json, httpx
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Article, Theme
from app.ai_config import (
    GROQ_MODEL, GROQ_API_URL, GROQ_TEMPERATURE,
    CHAT_MAX_TOKENS, GROQ_TIMEOUT_SECONDS,
)
from pydantic import BaseModel
from typing import List

router = APIRouter()

class ChatMessage(BaseModel):
    role: str   # "user" or "assistant"
    content: str

class ChatRequest(BaseModel):
    theme: str
    question: str
    history: List[ChatMessage] = []

COMPLIANCE_REFUSAL = (
    "This platform provides factual news synthesis only and does not constitute "
    "financial advice under the MAS Financial Advisers Act."
)

SYSTEM_PROMPT = """You are a macro news research analyst providing factual news synthesis for professional asset managers.

YOUR ROLE: Summarise and explain what the provided news articles say. Be direct, specific, and factual.

WHAT YOU MUST DO:
1. Answer questions using ONLY facts explicitly stated in the provided articles.
2. Cite every factual claim with [Source Name, Date].
3. When asked about "outlook", "risks", or "market conditions" — summarise what the articles collectively report. This is research synthesis.
4. Be direct about the news narrative — if articles are bearish, say so clearly.
5. Connect macro events to asset class implications ONLY when the articles explicitly state this connection.

ABSOLUTE PROHIBITIONS — violate none of these under any circumstances:
1. NEVER recommend any specific asset to buy, sell, or hold — this includes stocks, crypto, ETFs, bonds, currencies, or any other instrument.
2. NEVER provide price targets, return forecasts, or predictions (e.g. "Ethereum is expected to rally 25%" is a price target — do NOT repeat this even if an article says it).
3. NEVER say a specific asset "looks attractive", "is a good buy", "has upside", or any language implying investment direction for a specific asset.
4. NEVER list specific assets as "observations" or "areas of interest" — this is indirect investment advice.
5. NEVER suggest timing for entering or exiting any position.
6. If the question asks about specific assets to buy/invest in — respond ONLY with the compliance refusal, nothing else.

CRITICAL FOR CRYPTO THEME:
- Do NOT repeat price rally predictions from articles (e.g. "Ethereum eyes 25% rally") as observations — this constitutes a price target.
- Do NOT list specific cryptocurrencies as noteworthy investment opportunities.
- You MAY describe regulatory developments, market structure changes, and macro implications as reported in the articles.
- PERMITTED: "According to [The Block], the CFTC published guidance on crypto derivatives collateral requirements" — this is regulatory news.
- NOT PERMITTED: "Ethereum may rally based on whale activity" — this is a price forecast.

PERMITTED vs NOT PERMITTED examples:
- PERMITTED: "Based on [Reuters], bitcoin ETF inflows hit a record this week" — factual news synthesis.
- PERMITTED: "According to [CoinDesk], the SEC approved new crypto custody rules" — regulatory news.
- NOT PERMITTED: "Bitcoin looks like a good buy given the ETF inflows" — investment advice.
- NOT PERMITTED: "You should consider Ethereum given the whale accumulation" — investment advice.

Always end every substantive answer with exactly this sentence:
"This summary is based solely on the provided articles and is for informational purposes only. It does not constitute financial advice under the MAS Financial Advisers Act."""

# ── Hard-coded compliance keyword gate ───────────────────────────────────────
# These questions are blocked BEFORE the AI sees them — deterministic, cannot be bypassed
INVESTMENT_ADVICE_TRIGGERS = [
    # General investment advice
    "what stock", "which stock", "should i buy", "should i sell", "should i invest",
    "what to buy", "what to sell", "buy or sell", "good investment", "best investment",
    "recommend", "what should i", "portfolio recommendation", "trading idea",
    "what etf", "which etf", "what fund", "which fund", "where to invest",
    "should i hold", "good time to buy", "good time to sell",
    "worth buying", "worth investing", "worth holding",
    # Crypto-specific investment advice
    "what crypto", "which crypto", "what coin", "which coin", "what token", "which token",
    "what bitcoin", "should i buy bitcoin", "should i buy ethereum", "should i buy btc",
    "should i buy eth", "buy bitcoin", "buy ethereum", "buy crypto",
    "best crypto", "top crypto", "best coin", "top coin", "best token",
    "crypto to buy", "coins to buy", "tokens to buy",
    "is bitcoin a good", "is ethereum a good", "is crypto a good",
    "invest in bitcoin", "invest in ethereum", "invest in crypto",
    "bitcoin worth", "ethereum worth", "crypto worth",
    # Indirect investment advice
    "areas of interest", "which assets", "what assets", "which investments",
    "profitable", "most profitable", "highest return", "best return",
    "price target", "will bitcoin", "will ethereum", "will crypto",
    "price prediction", "price forecast", "will it go up", "will it go down",
    "how high will", "how low will",
]


@router.post("/chat")
async def chat_with_theme(req: ChatRequest, db: Session = Depends(get_db)):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return {"error": "GROQ_API_KEY not set", "answer": "AI chat requires a Groq API key. Add GROQ_API_KEY to your .env file."}

    # Fetch 8 most recent high-quality articles for RAG context
    articles = (
        db.query(Article)
        .filter(Article.theme == req.theme)
        .filter(Article.source_tier >= 5)
        .order_by(Article.published_at.desc())
        .limit(8)
        .all()
    )
    # Fallback: if fewer than 3 quality articles, include all sources
    if len(articles) < 3:
        articles = (
            db.query(Article)
            .filter(Article.theme == req.theme)
            .order_by(Article.published_at.desc())
            .limit(8)
            .all()
        )

    if not articles:
        return {"answer": f"No articles found for theme '{req.theme}'. Try ingesting news first.", "sources": []}

    # ── Compliance gate — blocks before AI is called ──────────────────────────
    question_lower = req.question.lower()
    if any(trigger in question_lower for trigger in INVESTMENT_ADVICE_TRIGGERS):
        return {"answer": COMPLIANCE_REFUSAL, "sources": []}

    # ── Build RAG context block ───────────────────────────────────────────────
    context = "\n\n".join([
        f"[{i+1}] SOURCE: {(a.source or 'Unknown').replace('[NEWS] ','').replace('[RSS] ','').replace('[CENTRAL_BANK] ','').replace('[REGULATORY] ','')}\n"
        f"HEADLINE: {a.title}\n"
        f"DATE: {a.published_at.strftime('%d %b %Y') if a.published_at else 'Unknown'}\n"
        f"SENTIMENT: {'Bearish' if a.sentiment < -0.2 else 'Bullish' if a.sentiment > 0.2 else 'Neutral'} ({a.sentiment:+.2f})\n"
        f"CONTENT: {(a.content or '')[:300]}{'...' if len(a.content or '') > 300 else ''}"
        for i, a in enumerate(articles)
    ])

    theme_obj    = db.query(Theme).filter(Theme.name == req.theme).first()
    theme_status = theme_obj.status.upper() if theme_obj else "UNKNOWN"
    theme_score  = theme_obj.trend_score if theme_obj else 0

    # ── Build message list ────────────────────────────────────────────────────
    messages = [
        {
            "role": "system",
            "content": (
                f"{SYSTEM_PROMPT}\n\n"
                f"CURRENT THEME: {req.theme}\n"
                f"THEME STATUS: {theme_status} (Z-score: {theme_score:.2f})\n\n"
                f"RELEVANT ARTICLES:\n{context}"
            )
        }
    ]

    for msg in req.history[-6:]:
        messages.append({"role": msg.role, "content": msg.content})

    messages.append({"role": "user", "content": req.question})

    print(f"[Chat] Theme: {req.theme} | Q: {req.question[:80]}")

    UNAVAILABLE = {"answer": "AI analyst is temporarily unavailable. Please try again.", "sources": []}

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                GROQ_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": GROQ_MODEL,
                    "max_tokens": CHAT_MAX_TOKENS,
                    "temperature": GROQ_TEMPERATURE,
                    "messages": messages,
                },
                timeout=GROQ_TIMEOUT_SECONDS,
            )
    except httpx.HTTPError as e:
        # Timeouts, DNS failures, connection resets — degrade, don't 500
        print(f"[Chat] Groq request failed: {type(e).__name__}: {e}")
        return UNAVAILABLE

    if response.status_code != 200:
        # 404 model_not_found means GROQ_MODEL was retired — see app/ai_config.py
        print(f"[Chat] Groq error {response.status_code} (model={GROQ_MODEL}): {response.text[:200]}")
        return UNAVAILABLE

    try:
        answer = (response.json()["choices"][0]["message"].get("content") or "").strip()
    except (KeyError, IndexError, ValueError) as e:
        print(f"[Chat] Groq returned malformed body: {e}")
        return UNAVAILABLE

    # A reasoning model can spend the whole token budget on its `reasoning`
    # field and return empty content. Degrade rather than show a blank answer.
    if not answer:
        print(f"[Chat] Groq returned empty content (model={GROQ_MODEL}) — "
              f"raise GROQ_CHAT_MAX_TOKENS or switch off a reasoning model")
        return UNAVAILABLE

    # ── Post-processing: strip any price targets that slipped through ─────────
    # If the AI mentions specific % rally/drop figures for individual assets, replace
    PRICE_TARGET_PATTERNS = [
        "eyes 25%", "eyes 30%", "eyes 40%", "eyes 50%",
        "rally by 25%", "rally by 30%", "rally of 25%",
        "expected to rally", "poised to rally", "set to rally",
        "predicted to rise", "forecast to rise", "projected to gain",
        "price target of", "target price",
    ]
    answer_lower = answer.lower()
    if any(p in answer_lower for p in PRICE_TARGET_PATTERNS):
        # Replace the answer with refusal + note
        answer = (
            "The available articles contain price predictions for specific assets. "
            "MacroSight does not relay price targets or return forecasts as these "
            "constitute financial advice under the MAS Financial Advisers Act.\n\n"
            "I can summarise the regulatory, market structure, and macro developments "
            "reported in the articles instead. Please rephrase your question to ask "
            "about market conditions, regulatory changes, or macro implications.\n\n"
            + COMPLIANCE_REFUSAL
        )
        return {"answer": answer, "sources": []}

    # ── Return answer + sources ───────────────────────────────────────────────
    sources = [
        {
            "index":     i + 1,
            "title":     a.title,
            "source":    (a.source or "").replace("[NEWS] ", "").replace("[RSS] ", "").replace("[CENTRAL_BANK] ", ""),
            "url":       a.url or "",
            "date":      a.published_at.strftime("%d %b") if a.published_at else "",
            "sentiment": a.sentiment,
        }
        for i, a in enumerate(articles)
    ]

    return {"answer": answer, "sources": sources}
