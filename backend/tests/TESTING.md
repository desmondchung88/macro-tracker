# MacroSight Backend — Chat (Groq RAG) Test Suite

Unit tests for `POST /api/chat` ([app/routers/chat.py](../app/routers/chat.py)),
the Llama-3.1-on-Groq RAG chatbot. **42 tests, all passing.**

## How to run

```bash
cd backend
pip install -r requirements-dev.txt   # pytest + fastapi + sqlalchemy + httpx
pytest tests/ -v
```

No Postgres, no network, no API key needed — the suite is fully hermetic:

| Dependency | Replaced with |
|---|---|
| PostgreSQL | SQLite in-memory (fresh DB per test, `StaticPool`) |
| Groq API | Fake `httpx.AsyncClient` injected at the module seam; records every outbound payload so tests assert on the *prompt contract*, not just the response |
| `GROQ_API_KEY` | `monkeypatch.setenv` per test |

## What is covered

### 1. Configuration guards (2 tests)
Missing `GROQ_API_KEY` returns a helpful error body (not a 500), and the guard
fires before any DB work.

### 2. Empty-context handling (2 tests)
No articles for the theme → "No articles found" guidance, empty sources, and
— critically — **the LLM is never called with empty context**.

### 3. Compliance keyword gate (16 tests)
The deterministic pre-LLM gate (`INVESTMENT_ADVICE_TRIGGERS`) is exercised with
14 parametrized adversarial questions across every category: direct buy/sell,
instrument-picking (stock/ETF/crypto/coin), recommendations, price
targets/predictions, indirect advice ("areas of interest", "most profitable"),
and case-insensitivity. Each must return the MAS FAA refusal **and make zero
Groq calls**. Also pinned:
- a benign macro question passes through to the LLM, and
- a **documented false positive**: "What does the IMF recommend…" is refused
  because the gate is substring-based (`recommend`). The test pins this so a
  future fix to word-boundary matching consciously updates it.

### 4. RAG context construction (7 tests)
- Context capped at 8 articles.
- `source_tier >= 5` filter excludes community sources when ≥3 quality
  articles exist; falls back to all tiers when quality is scarce.
- Sentiment → label mapping (−0.5 → Bearish, +0.5 → Bullish, 0.0 → Neutral)
  appears in the system prompt.
- Theme status + Bollinger Z-score are injected (`THEME STATUS: HOT (Z-score: 2.34)`).
- Headline text actually reaches the prompt.

### 5. Prompt contract with Groq (4 tests)
Asserted against the *captured request payload*:
- `model == llama-3.1-8b-instant`, `temperature == 0.3`, `max_tokens == 600`
- `Authorization: Bearer <env key>`
- Conversation history truncated to the **last 6** messages
  (1 system + 6 history + 1 question = 8 messages)

### 6. Upstream failure handling (5 tests)
- Groq 500 and 429 → graceful "temporarily unavailable" answer, HTTP 200.
- httpx exceptions (timeout, connect/DNS error) → same graceful degradation,
  never a raw 500.
- A 200 response with a malformed JSON body (missing `choices`) → graceful
  degradation instead of a KeyError 500.

### 7. Price-target scrubber (5 tests)
Post-processing guardrail: if the LLM leaks phrases like "expected to rally" /
"price target of", the answer is replaced with the compliance refusal and
sources are emptied. Clean answers pass through byte-identical.

### 8. Response shape (2 tests)
Sources carry exactly `{index, title, source, url, date, sentiment}`, are
ordered newest-first with 1-based indices, and the `[NEWS] ` source-type
prefix is stripped for display.

## Design notes / conventions
- Tests mount **only the chat router** on a fresh FastAPI app — unit scope,
  no import of `app.main` (which runs DDL at import time; see review notes).
- `conftest.py` sets `DATABASE_URL=sqlite://` **before** importing any `app.*`
  module so the Postgres driver is never loaded.
- Fake-Groq default answer is a *clean* grounded response; tests that need a
  leaked price target opt in via `fake_groq.set_answer(...)`.

## Known gaps (next candidates)
- `trend_engine.py` uses Postgres-only `date_trunc` → needs a Postgres
  testcontainer or query refactor before it can be unit-tested the same way.
- No tests yet for `news.py` classify/dedup logic (pure functions —
  `classify_theme`, `score_sentiment`, `levenshtein_similarity` are very
  testable) or the Kotlin market-service (`@DataJpaTest`).
