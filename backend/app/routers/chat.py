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

SYSTEM_PROMPT = """You are a senior macro analyst at a top-tier asset management firm with deep expertise in global markets.

You will be given a set of real news articles about a macro theme, followed by a question from a portfolio manager.

Your job:
- Answer the question using ONLY the provided articles as evidence
- Be specific — reference actual headlines, events, and data points from the articles
- Cite your sources inline using [Source Name] format
- Keep answers concise but substantive — 3-5 sentences max per point
- Flag if the articles don't contain enough information to fully answer the question
- Always connect your answer to asset class implications (equities, fx, rates, credit)

Do NOT make up information not in the articles. If you don't know, say so."""

@router.post("/chat")
async def chat_with_theme(req: ChatRequest, db: Session = Depends(get_db)):
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return {"error": "GROQ_API_KEY not set", "answer": "AI chat requires a Groq API key. Add GROQ_API_KEY to your .env file."}

    # Fetch 8 most recent high-quality articles for this theme
    articles = (
        db.query(Article)
        .filter(Article.theme == req.theme)
        .order_by(Article.published_at.desc())
        .limit(8)
        .all()
    )

    if not articles:
        return {"answer": f"No articles found for theme '{req.theme}'. Try ingesting news first.", "sources": []}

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
