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


# ── Batch scoring — 1 API call for N headlines ───────────────────────────────
async def finbert_batch_score(titles: list[str]) -> list[tuple[float, str]]:
    """
    Score a batch of headlines in one HuggingFace API call.
    Splits into chunks of 64 to stay within HF free tier limits.
    Falls back to keyword scorer for each title if API unavailable.

    Returns: list of (score, method) tuples in same order as input titles.
    """
    if not titles:
        return []

    BATCH_SIZE = 64  # safe limit under HF free tier cap of ~100

    # Tier 2: local model batch
    if FINBERT_LOCAL and not HF_API_KEY:
        pipe = _load_local_pipeline()
        if pipe:
            try:
                results = []
                for i in range(0, len(titles), BATCH_SIZE):
                    chunk = [t.strip()[:512] for t in titles[i:i+BATCH_SIZE]]
                    outputs = pipe(chunk)
                    for out in outputs:
                        scores = out if isinstance(out, list) else [out]
                        results.append((_scores_to_float(scores), "finbert-local"))
                logger.info(f"[FinBERT-local-batch] Scored {len(titles)} titles")
                return results
            except Exception as e:
                logger.warning(f"[FinBERT-local-batch] Failed: {e}")

    # Tier 1: HuggingFace API batch
    if HF_API_KEY:
        all_scores: list[tuple[float, str]] = []
        chunks = [titles[i:i+BATCH_SIZE] for i in range(0, len(titles), BATCH_SIZE)]
        logger.info(f"[FinBERT-batch] Scoring {len(titles)} titles in {len(chunks)} chunk(s)")

        async with httpx.AsyncClient(timeout=30.0) as client:
            for chunk_idx, chunk in enumerate(chunks):
                inputs = [t.strip()[:512] for t in chunk]
                try:
                    resp = await client.post(
                        HF_API_URL,
                        headers={"Authorization": f"Bearer {HF_API_KEY}"},
                        json={"inputs": inputs},
                    )

                    if resp.status_code == 503:
                        # Model cold-starting — wait and retry once
                        logger.warning(f"[FinBERT-batch] Chunk {chunk_idx+1}: model loading, retrying in 15s...")
                        await asyncio.sleep(15)
                        resp = await client.post(
                            HF_API_URL,
                            headers={"Authorization": f"Bearer {HF_API_KEY}"},
                            json={"inputs": inputs},
                            timeout=30.0,
                        )

                    if resp.status_code == 429:
                        logger.warning(f"[FinBERT-batch] Chunk {chunk_idx+1}: rate limited, falling back to keyword")
                        for t in chunk:
                            from app.routers.news import score_sentiment as _kw
                            all_scores.append((_kw(t, ""), "keyword"))
                        continue

                    if resp.status_code != 200:
                        logger.warning(f"[FinBERT-batch] Chunk {chunk_idx+1}: error {resp.status_code}")
                        for t in chunk:
                            from app.routers.news import score_sentiment as _kw
                            all_scores.append((_kw(t, ""), "keyword"))
                        continue

                    data = resp.json()
                    # HF returns list of lists when batch input is sent
                    # e.g. [[{label,score},{label,score},{label,score}], [...], ...]
                    for item in data:
                        scores = item if isinstance(item, list) else [item]
                        all_scores.append((_scores_to_float(scores), "finbert-api"))

                    logger.info(f"[FinBERT-batch] Chunk {chunk_idx+1}/{len(chunks)}: {len(chunk)} titles scored")

                except httpx.TimeoutException:
                    logger.warning(f"[FinBERT-batch] Chunk {chunk_idx+1}: timeout, falling back to keyword")
                    for t in chunk:
                        from app.routers.news import score_sentiment as _kw
                        all_scores.append((_kw(t, ""), "keyword"))
                except Exception as e:
                    logger.warning(f"[FinBERT-batch] Chunk {chunk_idx+1}: {e}, falling back to keyword")
                    for t in chunk:
                        from app.routers.news import score_sentiment as _kw
                        all_scores.append((_kw(t, ""), "keyword"))

        finbert_count = sum(1 for _, m in all_scores if m == "finbert-api")
        keyword_count = sum(1 for _, m in all_scores if m == "keyword")
        logger.info(f"[FinBERT-batch] Complete: {finbert_count} FinBERT, {keyword_count} keyword fallback")
        return all_scores

    # Tier 3: all keyword fallback
    logger.info(f"[Keyword-batch] Scoring {len(titles)} titles via keyword scorer")
    from app.routers.news import score_sentiment as _kw
    return [(_kw(t, ""), "keyword") for t in titles]
