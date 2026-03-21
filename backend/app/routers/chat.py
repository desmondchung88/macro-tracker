"""
chat.py — RAG-powered "Deep Dive" chat for macro themes.

Given a theme and a user question, fetches the 8 most recent articles
as context and sends them to Groq Llama 3.1 to generate a grounded answer.
Every response cites which articles it used.
"""
import os, json, httpx
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Article, Theme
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

SYSTEM_PROMPT = """You are a macro news research analyst providing factual news synthesis for professional asset managers.

YOUR ROLE: Summarise, synthesise, and explain what the provided news articles say. Be direct, specific, and useful.

WHAT YOU MUST DO:
1. Answer questions thoroughly using the provided articles as evidence.
2. Cite every factual claim with [Source Name, Date].
3. When asked about "outlook", "themes", "risks", or "market conditions" — summarise what the articles collectively suggest, clearly attributed to the news. This is research synthesis, not financial advice.
4. Be direct — if the articles paint a bearish picture, say so. If they are mixed, say so. Describe the news narrative clearly.
5. Connect macro events to asset class implications when the articles support it (e.g. "According to [Reuters], rising rates typically pressure bond prices").

STRICT PROHIBITIONS — these are the only things you must refuse:
1. NEVER recommend specific securities, stocks, ETFs, or funds to buy or sell.
2. NEVER tell a user what they personally should do with their money.
3. NEVER provide price targets or return forecasts.
4. If directly asked "should I buy X" or "what stocks should I buy" — respond only with: "This platform provides factual news synthesis only and does not constitute financial advice. Please consult a licensed financial adviser."

IMPORTANT DISTINCTION:
- PERMITTED: "Based on [FT], the Fed's hawkish stance is pressuring bond markets" — this is news synthesis.
- NOT PERMITTED: "You should reduce your bond allocation" — this is personal financial advice.

Always end substantive answers with: "This summary is based solely on the provided articles and is for informational purposes only. It does not constitute financial advice."""

@router.post("/chat")
async def chat_with_theme(req: ChatRequest, db: Session = Depends(get_db)):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return {"error": "GROQ_API_KEY not set", "answer": "AI chat requires a Groq API key. Add GROQ_API_KEY to your .env file."}

    # Fetch 8 most recent high-quality articles for RAG context
    # Prioritise credibility tier — exclude low-quality community posts (tier <= 4)
    articles = (
        db.query(Article)
        .filter(Article.theme == req.theme)
        .filter(Article.source_tier >= 5)  # exclude Reddit/community noise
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

    # Hard-coded compliance gate — block investment advice requests before calling AI
    INVESTMENT_ADVICE_TRIGGERS = [
        "what stock", "which stock", "should i buy", "should i sell", "should i invest",
        "what to buy", "what to sell", "buy or sell", "good investment", "best investment",
        "recommend", "what should i", "portfolio recommendation", "trading idea",
        "what etf", "which etf", "what fund", "which fund", "where to invest",
        "what crypto", "which crypto", "worth buying", "worth investing",
        "should i hold", "good time to buy", "good time to sell",
    ]
    question_lower = req.question.lower()
    if any(trigger in question_lower for trigger in INVESTMENT_ADVICE_TRIGGERS):
        return {
            "answer": "This platform provides factual news synthesis only and does not constitute financial advice. Please consult a licensed financial adviser.",
            "sources": []
        }

    # Build context block — numbered for citation
    context = "\n\n".join([
        f"[{i+1}] SOURCE: {(a.source or 'Unknown').replace('[NEWS] ','').replace('[RSS] ','').replace('[CENTRAL_BANK] ','').replace('[REGULATORY] ','')}\n"
        f"HEADLINE: {a.title}\n"
        f"DATE: {a.published_at.strftime('%d %b %Y') if a.published_at else 'Unknown'}\n"
        f"SENTIMENT: {'Bearish' if a.sentiment < -0.2 else 'Bullish' if a.sentiment > 0.2 else 'Neutral'} ({a.sentiment:+.2f})\n"
        f"CONTENT: {(a.content or '')[:300]}{'...' if len(a.content or '') > 300 else ''}"
        for i, a in enumerate(articles)
    ])

    theme_obj = db.query(Theme).filter(Theme.name == req.theme).first()
    theme_status = theme_obj.status.upper() if theme_obj else "UNKNOWN"
    theme_score  = theme_obj.trend_score if theme_obj else 0

    # Build message history for multi-turn conversation
    messages = [
        {
            "role": "system",
            "content": f"{SYSTEM_PROMPT}\n\nCURRENT THEME: {req.theme}\nTHEME STATUS: {theme_status} (Z-score: {theme_score:.2f})\n\nRELEVANT ARTICLES:\n{context}"
        }
    ]

    # Include prior conversation turns
    for msg in req.history[-6:]:  # keep last 6 turns for context window efficiency
        messages.append({"role": msg.role, "content": msg.content})

    # Add current question
    messages.append({"role": "user", "content": req.question})

    print(f"[Chat] Theme: {req.theme} | Q: {req.question[:80]}")

    async with httpx.AsyncClient() as client:
        response = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "llama-3.1-8b-instant",
                "max_tokens": 600,
                "temperature": 0.4,
                "messages": messages,
            },
            timeout=30,
        )

    if response.status_code != 200:
        print(f"[Chat] Groq error {response.status_code}: {response.text[:200]}")
        return {"answer": "AI analyst is temporarily unavailable. Please try again.", "sources": []}

    answer = response.json()["choices"][0]["message"]["content"].strip()

    # Return answer + source list for frontend to display
    sources = [
        {
            "index": i + 1,
            "title": a.title,
            "source": (a.source or "").replace("[NEWS] ", "").replace("[RSS] ", "").replace("[CENTRAL_BANK] ", ""),
            "url": a.url or "",
            "date": a.published_at.strftime("%d %b") if a.published_at else "",
            "sentiment": a.sentiment,
        }
        for i, a in enumerate(articles)
    ]

    return {"answer": answer, "sources": sources}
