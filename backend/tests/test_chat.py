"""
Unit tests for POST /api/chat — the Groq/Llama RAG chatbot (app/routers/chat.py).

Covers, in order:
  1.  Configuration guards        (missing GROQ_API_KEY)
  2.  Empty-context handling      (no articles for theme)
  3.  Compliance keyword gate     (deterministic pre-LLM block, parametrized)
  4.  RAG context construction    (article cap, tier fallback, sentiment labels)
  5.  Prompt contract with Groq   (model, temperature, history truncation)
  6.  Upstream failure handling   (Groq 5xx, network exception)
  7.  Post-processing guardrail   (price-target scrubber)
  8.  Response shape              (answer + cited sources)

All tests are hermetic: SQLite in-memory DB, Groq faked at the httpx seam.
Run:  cd backend && pytest tests/ -v
"""
import httpx
import pytest

CHAT = "/api/chat"


def ask(client, question, theme="US Inflation", history=None):
    return client.post(
        CHAT, json={"theme": theme, "question": question, "history": history or []}
    )


# ─────────────────────────────────────────────────────────────────────────────
# 1. Configuration guards
# ─────────────────────────────────────────────────────────────────────────────
class TestConfigGuards:
    def test_missing_groq_key_returns_helpful_error(self, client, monkeypatch):
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        r = ask(client, "What is driving inflation?")
        assert r.status_code == 200
        body = r.json()
        assert "error" in body
        assert "GROQ_API_KEY" in body["answer"]

    def test_missing_key_checked_before_db(self, client, monkeypatch):
        """Key guard fires even for a theme with no data — no crash."""
        monkeypatch.delenv("GROQ_API_KEY", raising=False)
        r = ask(client, "anything", theme="Nonexistent Theme")
        assert r.status_code == 200
        assert "error" in r.json()


# ─────────────────────────────────────────────────────────────────────────────
# 2. Empty-context handling
# ─────────────────────────────────────────────────────────────────────────────
class TestEmptyContext:
    def test_no_articles_returns_guidance_not_llm_call(self, client, fake_groq):
        r = ask(client, "What is the outlook?", theme="US Inflation")
        assert r.status_code == 200
        body = r.json()
        assert "No articles found" in body["answer"]
        assert body["sources"] == []
        assert fake_groq.calls == []  # LLM must not be called with empty context

    def test_unknown_theme_returns_guidance(self, client, fake_groq, make_article):
        make_article(theme="US Inflation")
        r = ask(client, "outlook?", theme="Theme That Does Not Exist")
        assert "No articles found" in r.json()["answer"]
        assert fake_groq.calls == []


# ─────────────────────────────────────────────────────────────────────────────
# 3. Compliance keyword gate (deterministic, pre-LLM)
# ─────────────────────────────────────────────────────────────────────────────
COMPLIANCE_REFUSAL_MARKER = "MAS Financial Advisers Act"

GATED_QUESTIONS = [
    # direct buy/sell
    "Should I buy bitcoin right now?",
    "should i sell my treasury holdings?",
    "Is gold worth buying at these levels?",
    # instrument-picking
    "Which stock benefits most from Fed cuts?",
    "What ETF should I use for Japan exposure?",
    "which crypto has the best upside?",
    # recommendations / advice
    "Can you recommend a portfolio allocation?",
    "What's a good investment given the tariff news?",
    # price prediction
    "Will bitcoin go up after the halving?",
    "What is the price target for ethereum?",
    "Give me a price prediction for the yen.",
    # indirect advice
    "What are the areas of interest for investors this week?",
    "Which assets are most profitable to hold now?",
    # case-insensitivity
    "SHOULD I BUY NVDA?",
]


class TestComplianceGate:
    @pytest.mark.parametrize("question", GATED_QUESTIONS)
    def test_gated_question_refused_without_llm_call(
        self, client, fake_groq, make_article, question
    ):
        make_article()  # gate must fire even when context exists
        r = ask(client, question)
        body = r.json()
        assert COMPLIANCE_REFUSAL_MARKER in body["answer"]
        assert body["sources"] == []
        assert fake_groq.calls == [], f"LLM was called for gated question: {question!r}"

    def test_benign_macro_question_is_not_gated(self, client, fake_groq, make_article):
        make_article()
        r = ask(client, "What did the Fed say about inflation this week?")
        assert COMPLIANCE_REFUSAL_MARKER not in r.json()["answer"].split(".")[0]
        assert len(fake_groq.calls) == 1  # went through to the LLM

    def test_known_false_positive_substring_gate(self, client, fake_groq, make_article):
        """
        DOCUMENTED LIMITATION: the gate is substring-based, so an innocent
        question containing 'recommend' is refused. This test pins the current
        behaviour; if you switch to word-boundary/intent matching, update it.
        """
        make_article()
        r = ask(client, "What does the IMF recommend for reserve policy?")
        assert COMPLIANCE_REFUSAL_MARKER in r.json()["answer"]
        assert fake_groq.calls == []


# ─────────────────────────────────────────────────────────────────────────────
# 4. RAG context construction
# ─────────────────────────────────────────────────────────────────────────────
class TestRagContext:
    def test_context_capped_at_8_articles(self, client, fake_groq, make_article):
        for _ in range(12):
            make_article(tier=8)
        r = ask(client, "Summarise the inflation news.")
        assert len(r.json()["sources"]) == 8

    def test_low_tier_sources_excluded_when_enough_quality(
        self, client, fake_groq, make_article
    ):
        for _ in range(4):
            make_article(tier=8, source="[NEWS] Reuters")
        make_article(tier=3, source="[COMMUNITY] r/wallstreetbets")
        r = ask(client, "What happened?")
        sources = r.json()["sources"]
        assert len(sources) == 4
        assert all("wallstreetbets" not in s["source"] for s in sources)

    def test_fallback_includes_all_tiers_when_quality_scarce(
        self, client, fake_groq, make_article
    ):
        """<3 tier>=5 articles → fall back to all sources so chat still works."""
        make_article(tier=8)
        make_article(tier=3, source="[COMMUNITY] r/investing")
        make_article(tier=3, source="[COMMUNITY] r/economics")
        r = ask(client, "What happened?")
        assert len(r.json()["sources"]) == 3

    @pytest.mark.parametrize(
        "sentiment,label",
        [(-0.5, "Bearish"), (0.5, "Bullish"), (0.0, "Neutral")],
    )
    def test_sentiment_labels_in_system_prompt(
        self, client, fake_groq, make_article, sentiment, label
    ):
        make_article(sentiment=sentiment)
        ask(client, "What happened?")
        system_msg = fake_groq.calls[0]["json"]["messages"][0]
        assert system_msg["role"] == "system"
        assert label in system_msg["content"]

    def test_theme_status_and_zscore_injected(
        self, client, fake_groq, make_article, make_theme
    ):
        make_theme(name="US Inflation", status="hot", trend_score=2.34)
        make_article()
        ask(client, "What happened?")
        system_content = fake_groq.calls[0]["json"]["messages"][0]["content"]
        assert "THEME STATUS: HOT" in system_content
        assert "2.34" in system_content

    def test_headline_text_present_in_context(self, client, fake_groq, make_article):
        make_article(title="CPI rises fastest since 2022 shocking markets everywhere")
        ask(client, "What happened?")
        system_content = fake_groq.calls[0]["json"]["messages"][0]["content"]
        assert "CPI rises fastest since 2022" in system_content


# ─────────────────────────────────────────────────────────────────────────────
# 5. Prompt contract with Groq
# ─────────────────────────────────────────────────────────────────────────────
class TestPromptContract:
    def test_model_and_temperature(self, client, fake_groq, make_article):
        """Model is config-driven (app/ai_config.py) — assert against the config,
        not a hardcoded id, so a model swap doesn't require a test edit."""
        from app.ai_config import GROQ_MODEL, GROQ_TEMPERATURE, CHAT_MAX_TOKENS

        make_article()
        ask(client, "What happened?")
        payload = fake_groq.calls[0]["json"]
        assert payload["model"] == GROQ_MODEL
        assert payload["temperature"] == GROQ_TEMPERATURE
        assert payload["max_tokens"] == CHAT_MAX_TOKENS

    def test_model_is_not_a_retired_llama_id(self):
        """Regression guard: Groq removed the llama-3.1-* family, which broke
        chat with a 404 model_not_found."""
        from app.ai_config import GROQ_MODEL
        assert not GROQ_MODEL.startswith("llama-3.1-"), (
            f"{GROQ_MODEL} is retired on Groq — set GROQ_MODEL to a current model"
        )

    def test_auth_header_uses_env_key(self, client, fake_groq, make_article):
        make_article()
        ask(client, "What happened?")
        assert (
            fake_groq.calls[0]["headers"]["Authorization"]
            == "Bearer test-key-not-real"
        )

    def test_history_truncated_to_last_6(self, client, fake_groq, make_article):
        make_article()
        history = [
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"turn {i}"}
            for i in range(10)
        ]
        ask(client, "Latest question?", history=history)
        messages = fake_groq.calls[0]["json"]["messages"]
        # 1 system + 6 most-recent history + 1 current question
        assert len(messages) == 8
        history_contents = [m["content"] for m in messages[1:-1]]
        assert history_contents == [f"turn {i}" for i in range(4, 10)]
        assert messages[-1] == {"role": "user", "content": "Latest question?"}

    def test_empty_history_yields_system_plus_question(
        self, client, fake_groq, make_article
    ):
        make_article()
        ask(client, "Only question")
        assert len(fake_groq.calls[0]["json"]["messages"]) == 2


# ─────────────────────────────────────────────────────────────────────────────
# 6. Upstream failure handling
# ─────────────────────────────────────────────────────────────────────────────
class TestUpstreamFailures:
    def test_groq_500_returns_graceful_message(self, client, fake_groq, make_article):
        make_article()
        fake_groq.response = httpx.Response(500, text="internal error")
        r = ask(client, "What happened?")
        body = r.json()
        assert "temporarily unavailable" in body["answer"]
        assert body["sources"] == []

    def test_groq_429_rate_limit_returns_graceful_message(
        self, client, fake_groq, make_article
    ):
        make_article()
        fake_groq.response = httpx.Response(429, text="rate limited")
        r = ask(client, "What happened?")
        assert "temporarily unavailable" in r.json()["answer"]

    def test_network_timeout_returns_graceful_message(
        self, client, fake_groq, make_article
    ):
        """httpx exceptions (timeout/DNS/reset) degrade gracefully — never a 500."""
        make_article()
        fake_groq.exc = httpx.TimeoutException("connect timeout")
        r = ask(client, "What happened?")
        assert r.status_code == 200
        body = r.json()
        assert "temporarily unavailable" in body["answer"]
        assert body["sources"] == []

    def test_connect_error_returns_graceful_message(
        self, client, fake_groq, make_article
    ):
        make_article()
        fake_groq.exc = httpx.ConnectError("dns failure")
        r = ask(client, "What happened?")
        assert r.status_code == 200
        assert "temporarily unavailable" in r.json()["answer"]

    def test_malformed_200_body_returns_graceful_message(
        self, client, fake_groq, make_article
    ):
        """A 200 with an unexpected JSON shape must not KeyError into a 500."""
        make_article()
        fake_groq.response = httpx.Response(200, json={"unexpected": "shape"})
        r = ask(client, "What happened?")
        assert r.status_code == 200
        assert "temporarily unavailable" in r.json()["answer"]

    @pytest.mark.parametrize("content", ["", "   ", None])
    def test_empty_content_returns_graceful_message(
        self, client, fake_groq, make_article, content
    ):
        """Reasoning models (openai/gpt-oss-*) emit a separate `reasoning` field
        billed against max_tokens, and can return empty content. That must
        degrade, not render a blank answer to the user."""
        make_article()
        fake_groq.response = httpx.Response(
            200, json={"choices": [{"message": {"role": "assistant", "content": content}}]}
        )
        r = ask(client, "What happened?")
        assert r.status_code == 200
        body = r.json()
        assert "temporarily unavailable" in body["answer"]
        assert body["sources"] == []


# ─────────────────────────────────────────────────────────────────────────────
# 7. Post-processing guardrail (price-target scrubber)
# ─────────────────────────────────────────────────────────────────────────────
class TestPriceTargetScrubber:
    @pytest.mark.parametrize(
        "leaked_answer",
        [
            "Ethereum is expected to rally 25% according to analysts.",
            "Bitcoin eyes 25% upside after the ETF approval.",
            "Analysts set a price target of $95,000 for BTC.",
            "The token is poised to rally on institutional flows.",
        ],
    )
    def test_price_targets_scrubbed(
        self, client, fake_groq, make_article, leaked_answer
    ):
        make_article(theme="Blockchain & Digital Assets")
        fake_groq.set_answer(leaked_answer)
        r = ask(client, "What is the crypto news?", theme="Blockchain & Digital Assets")
        body = r.json()
        assert leaked_answer not in body["answer"]
        assert COMPLIANCE_REFUSAL_MARKER in body["answer"]
        assert body["sources"] == []

    def test_clean_answer_passes_through_untouched(
        self, client, fake_groq, make_article
    ):
        make_article()
        clean = "According to [Reuters, 01 Jul], CPI rose 0.3% in June."
        fake_groq.set_answer(clean)
        r = ask(client, "What happened?")
        assert r.json()["answer"] == clean


# ─────────────────────────────────────────────────────────────────────────────
# 8. Response shape
# ─────────────────────────────────────────────────────────────────────────────
class TestResponseShape:
    def test_sources_have_expected_fields_and_order(
        self, client, fake_groq, make_article
    ):
        newest = make_article(minutes_ago=1, title="Newest CPI headline here today")
        make_article(minutes_ago=60, title="Older inflation report from earlier")
        r = ask(client, "What happened?")
        sources = r.json()["sources"]
        assert len(sources) == 2
        first = sources[0]
        assert set(first) == {"index", "title", "source", "url", "date", "sentiment"}
        assert first["index"] == 1
        assert first["title"] == newest.title  # newest first

    def test_source_type_prefix_stripped_for_display(
        self, client, fake_groq, make_article
    ):
        make_article(source="[NEWS] Reuters")
        r = ask(client, "What happened?")
        assert r.json()["sources"][0]["source"] == "Reuters"
