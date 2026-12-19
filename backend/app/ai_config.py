"""
ai_config.py — single source of truth for the Groq LLM configuration.

Both the RAG chat (routers/chat.py) and risk generation (routers/risks.py)
read from here, so a model change is one edit — or, in production, one
environment variable.

WHY THIS EXISTS
---------------
Groq retires models without notice. `llama-3.1-8b-instant` was the original
model and was removed from the platform entirely, which broke chat and risk
generation with a 404 ("model_not_found"). Hardcoding a model id in two
routers made that a code change; it should be config.

CHOOSING A MODEL
----------------
List what your key can actually use:

    curl https://api.groq.com/openai/v1/models \
      -H "Authorization: Bearer $GROQ_API_KEY"

Avoid reasoning models (the `openai/gpt-oss-*` family) for this app unless you
raise MAX_TOKENS substantially. They emit a separate `reasoning` field that is
billed against the same max_tokens budget, so a 600-token cap can be consumed
entirely by reasoning and return empty content — which surfaces to the user as
a blank answer rather than an error.
"""
import os

# Override in production with GROQ_MODEL rather than editing this file.
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")

GROQ_API_URL = os.getenv(
    "GROQ_API_URL", "https://api.groq.com/openai/v1/chat/completions"
)

# Lower temperature = more factual, less creative. Matters for a tool whose
# answers must stay grounded in the cited articles.
GROQ_TEMPERATURE = float(os.getenv("GROQ_TEMPERATURE", "0.3"))

# Token ceiling per response. Chat answers are prose; risk generation returns
# a JSON array and needs more headroom.
CHAT_MAX_TOKENS = int(os.getenv("GROQ_CHAT_MAX_TOKENS", "600"))
RISK_MAX_TOKENS = int(os.getenv("GROQ_RISK_MAX_TOKENS", "1024"))

GROQ_TIMEOUT_SECONDS = float(os.getenv("GROQ_TIMEOUT_SECONDS", "30"))
