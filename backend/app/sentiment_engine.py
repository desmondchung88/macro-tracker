"""
sentiment_engine.py
────────────────────────────────────────────────────────────────────────────────
FinBERT-powered sentiment scoring for financial news headlines.

FinBERT is a BERT model fine-tuned on 10,000+ financial news sentences by
Prosus AI (https://huggingface.co/ProsusAI/finbert). It outputs three classes:
  positive → mapped to  +score  (Bullish)
  negative → mapped to  -score  (Bearish)
  neutral  → mapped to  ~0      (Neutral)

Three-tier strategy (graceful degradation):
  1. HuggingFace Inference API  — zero setup, free tier, no GPU required
  2. Local transformers model   — runs in Docker if FINBERT_LOCAL=true
  3. Keyword scorer fallback    — original weighted scorer, always available

Set in .env:
  HUGGINGFACE_API_KEY=hf_xxx   → enables HF Inference API (recommended)
  FINBERT_LOCAL=true           → load model locally (no API key needed)
  (neither set)                → falls back to keyword scorer
"""

import os
import asyncio
import logging
import time
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

HF_API_URL    = "https://api-inference.huggingface.co/models/ProsusAI/finbert"
HF_API_KEY    = os.getenv("HUGGINGFACE_API_KEY", "")
FINBERT_LOCAL = os.getenv("FINBERT_LOCAL", "false").lower() == "true"

# ── Local model (lazy-loaded only if FINBERT_LOCAL=true) ─────────────────────
_local_pipeline = None
_local_load_attempted = False

def _load_local_pipeline():
    global _local_pipeline, _local_load_attempted
    if _local_load_attempted:
        return _local_pipeline
    _local_load_attempted = True
    try:
        from transformers import pipeline as hf_pipeline
        logger.info("[FinBERT] Loading local model ProsusAI/finbert ...")
        t0 = time.time()
        _local_pipeline = hf_pipeline(
            "text-classification",
            model="ProsusAI/finbert",
            tokenizer="ProsusAI/finbert",
            top_k=None,
            truncation=True,
            max_length=512,
        )
        logger.info(f"[FinBERT] Local model loaded in {time.time()-t0:.1f}s")
        return _local_pipeline
    except Exception as e:
        logger.error(f"[FinBERT] Failed to load local model: {e}")
        return None


def _scores_to_float(scores: list) -> float:
    """
    Convert FinBERT output to single float in [-1, +1].
    Formula: positive_prob - negative_prob
    Neutral class naturally produces near-zero result.
    """
    label_map = {item["label"].lower(): item["score"] for item in scores}
    pos = label_map.get("positive", 0.0)
    neg = label_map.get("negative", 0.0)
    return round(max(-1.0, min(1.0, pos - neg)), 3)


def _keyword_fallback(title: str, content: str) -> float:
    from app.routers.news import score_sentiment as _kw_score
    return _kw_score(title, content)


# ── HuggingFace Inference API (async) ────────────────────────────────────────
async def _score_via_hf_api(text: str) -> Optional[float]:
    if not HF_API_KEY:
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                HF_API_URL,
                headers={"Authorization": f"Bearer {HF_API_KEY}"},
                json={"inputs": text},
            )
        if resp.status_code == 503:
            logger.warning("[FinBERT] HF model cold-starting (503), retrying in 12s...")
            await asyncio.sleep(12)
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(
                    HF_API_URL,
                    headers={"Authorization": f"Bearer {HF_API_KEY}"},
                    json={"inputs": text},
                )
        if resp.status_code == 429:
            logger.warning("[FinBERT] HF API rate limited — using keyword fallback")
            return None
        if resp.status_code != 200:
            logger.warning(f"[FinBERT] HF API error {resp.status_code}: {resp.text[:120]}")
            return None
        data = resp.json()
        scores = data[0] if isinstance(data[0], list) else data
        return _scores_to_float(scores)
    except httpx.TimeoutException:
        logger.warning("[FinBERT] HF API timeout — using keyword fallback")
        return None
    except Exception as e:
        logger.warning(f"[FinBERT] HF API call failed: {e}")
        return None


def _score_via_hf_api_sync(text: str) -> Optional[float]:
    """Synchronous HF API call for rescore endpoint."""
    if not HF_API_KEY:
        return None
    try:
        resp = httpx.post(
            HF_API_URL,
            headers={"Authorization": f"Bearer {HF_API_KEY}"},
            json={"inputs": text},
            timeout=10.0,
        )
        if resp.status_code == 503:
            logger.warning("[FinBERT] HF model cold-starting (503), retrying in 12s...")
            time.sleep(12)
            resp = httpx.post(
                HF_API_URL,
                headers={"Authorization": f"Bearer {HF_API_KEY}"},
                json={"inputs": text},
                timeout=20.0,
            )
        if resp.status_code != 200:
            return None
        data = resp.json()
        scores = data[0] if isinstance(data[0], list) else data
        return _scores_to_float(scores)
    except Exception as e:
        logger.warning(f"[FinBERT-sync] HF API failed: {e}")
        return None


def _score_via_local(text: str) -> Optional[float]:
    pipe = _load_local_pipeline()
    if pipe is None:
        return None
    try:
        result = pipe(text)
        scores = result[0] if isinstance(result[0], list) else result
        return _scores_to_float(scores)
    except Exception as e:
        logger.warning(f"[FinBERT] Local inference failed: {e}")
        return None


# ── Public interface ──────────────────────────────────────────────────────────
async def finbert_score(title: str, content: str = "") -> tuple[float, str]:
    """
    Score a financial headline. Returns (score, method).
    Priority: HF API → local model → keyword fallback.
    FinBERT is fed only the headline — trained on short financial sentences.
    """
    input_text = title.strip()[:512]

    if HF_API_KEY:
        score = await _score_via_hf_api(input_text)
        if score is not None:
            logger.debug(f"[FinBERT-API] '{title[:60]}' → {score:+.3f}")
            return score, "finbert-api"

    if FINBERT_LOCAL:
        score = _score_via_local(input_text)
        if score is not None:
            logger.debug(f"[FinBERT-local] '{title[:60]}' → {score:+.3f}")
            return score, "finbert-local"

    score = _keyword_fallback(title, content)
    logger.debug(f"[Keyword] '{title[:60]}' → {score:+.3f}")
    return score, "keyword"


def finbert_score_sync(title: str, content: str = "") -> tuple[float, str]:
    """
    Synchronous wrapper for rescore endpoint.
    Priority: HF API (sync) → local model → keyword fallback.
    """
    input_text = title.strip()[:512]

    if HF_API_KEY:
        score = _score_via_hf_api_sync(input_text)
        if score is not None:
            return score, "finbert-api"

    if FINBERT_LOCAL:
        score = _score_via_local(input_text)
        if score is not None:
            return score, "finbert-local"

    score = _keyword_fallback(title, content)
    return score, "keyword"


def get_sentiment_method() -> str:
    """Human-readable description of active sentiment method — shown in /health."""
    if HF_API_KEY:
        return "FinBERT (ProsusAI/finbert) via HuggingFace Inference API"
    if FINBERT_LOCAL:
        return "FinBERT (ProsusAI/finbert) — local transformers pipeline"
    return "Weighted keyword scorer (set HUGGINGFACE_API_KEY to upgrade to FinBERT)"
