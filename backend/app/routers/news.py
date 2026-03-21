import os, httpx, asyncio, xml.etree.ElementTree as ET
from app.sentiment_engine import finbert_score, finbert_score_sync, get_sentiment_method
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, BackgroundTasks
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import Article, Theme

router = APIRouter()

# ── NewsAPI queries ────────────────────────────────────────────────────────────
MACRO_QUERIES = [
    "inflation CPI consumer price index",
    "core PCE price index federal reserve",
    "US inflation data economic",
    "Federal Reserve interest rates Powell",
    "FOMC meeting monetary policy decision",
    "fed rate hike cut basis points",
    "China economy GDP slowdown",
    "China factory output manufacturing PMI",
    "PBOC yuan renminbi policy",
    "Bank of Japan yield curve control",
    "yen JPY BOJ monetary policy",
    "ECB European Central Bank rates Lagarde",
    "Europe energy crisis natural gas",
    "emerging markets currency dollar strength",
    "EM capital outflows sovereign debt",
]

# ── General financial RSS feeds ───────────────────────────────────────────────
RSS_FEEDS = [
    ("Reuters Business",  "https://feeds.reuters.com/reuters/businessNews"),
    ("Reuters Markets",   "https://feeds.reuters.com/reuters/companyNews"),
    ("CNBC Economy",      "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
    ("MarketWatch",       "https://feeds.content.dowjones.io/public/rss/mw_realtimeheadlines"),
    ("Investing.com",     "https://www.investing.com/rss/news.rss"),
    ("Yahoo Finance",     "https://finance.yahoo.com/news/rssindex"),
]

# ── Central bank official RSS feeds ──────────────────────────────────────────
CENTRAL_BANK_FEEDS = [
    ("Federal Reserve",   "https://www.federalreserve.gov/feeds/press_all.xml"),
    ("Federal Reserve Research", "https://www.federalreserve.gov/feeds/feds.xml"),
    ("ECB Press",         "https://www.ecb.europa.eu/rss/press.html"),
    ("ECB Research",      "https://www.ecb.europa.eu/rss/pub.html"),
    ("Bank of Japan",     "https://www.boj.or.jp/en/rss/news.xml"),
    ("MAS Singapore",     "https://www.mas.gov.sg/news/rss"),
    ("Bank of England",   "https://www.bankofengland.co.uk/rss/publications"),
]

# ── SEC / Regulatory RSS feeds ────────────────────────────────────────────────
REGULATORY_FEEDS = [
    ("SEC Press Releases", "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=&dateb=&owner=include&count=20&output=atom"),
    ("SEC Risk Alerts",    "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=RR&dateb=&owner=include&count=20&output=atom"),
    ("CFTC News",          "https://www.cftc.gov/rss/pressreleases.xml"),
    ("BIS Research",       "https://www.bis.org/doclist/wppubls.rss"),
    ("IMF News",           "https://www.imf.org/en/News/RSS?language=eng"),
]

# ── Reddit communities ────────────────────────────────────────────────────────
REDDIT_SUBS = [
    ("r/investing",       "https://www.reddit.com/r/investing/top.json?limit=25&t=day"),
    ("r/economics",       "https://www.reddit.com/r/economics/top.json?limit=25&t=day"),
    ("r/wallstreetbets",  "https://www.reddit.com/r/wallstreetbets/top.json?limit=25&t=day"),
    ("r/finance",         "https://www.reddit.com/r/finance/top.json?limit=25&t=day"),
    ("r/MacroEconomics",  "https://www.reddit.com/r/MacroEconomics/top.json?limit=25&t=day"),
]

# ── YouTube channels (requires YOUTUBE_API_KEY) ───────────────────────────────
YOUTUBE_CHANNELS = [
    ("Bloomberg Television", "UCIALMKvObZNtJ6AmdCLP7Lg"),
    ("CNBC Television",      "UCvJJ_dzjViJCoLf5uKUTwoA"),
    ("Reuters",              "UChqUTb7kYRX8-EiaN3XFrSQ"),
    ("Financial Times",      "UCwP4gHMgOe5BPAOwONHs8wg"),
]

# ── Theme classifier ──────────────────────────────────────────────────────────
THEME_KEYWORDS = {
    "US Inflation": [
        "inflation", "cpi", "pce", "consumer price", "price index",
        "cost of living", "core inflation", "deflation", "prices rose",
        "prices fell", "price pressures", "wage growth", "tariff", "tariffs",
        "trade war", "import prices", "producer price", "ppi",
    ],
    "Federal Reserve Policy": [
        "federal reserve", "fed", "powell", "rate hike", "interest rate",
        "fomc", "monetary policy", "rate cut", "basis points", "tightening",
        "quantitative", "balance sheet", "fed funds", "reserve bank",
        "central bank", "rate decision", "bps", "rate pause", "pivot",
    ],
    "China Economic Slowdown": [
        # Macro policy
        "china gdp", "chinese economy", "pboc", "china growth", "china slowdown",
        "china recession", "china stimulus", "beijing policy", "xi jinping economy",
        "china rate", "loan prime rate", "china monetary", "china fiscal",
        # Trade & exports (macro level)
        "china trade surplus", "china exports", "china imports", "china tariff",
        "china trade war", "china supply chain", "renminbi", "yuan depreciation",
        "yuan appreciation", "china currency", "de-dollarization",
        # Property & consumption
        "china property", "chinese property", "evergrande", "china real estate",
        "china deflation", "china consumer", "china retail sales", "china spending",
        "china property market", "china home prices", "china housing",
        # Labour & demographics
        "china unemployment", "china youth unemployment", "china population",
        "china workforce", "china demographic", "china birth rate", "china aging",
        # Manufacturing & industry
        "china pmi", "caixin pmi", "china factory", "china manufacturing",
        "china industrial output", "china production", "china electric vehicle",
        "china tech", "china semiconductor", "china ai",
    ],
    "European Energy Crisis": [
        "ecb", "eurozone", "lagarde", "european central bank",
        "natural gas europe", "lng europe", "energy crisis europe", "european gas",
        "europe inflation", "euro area", "germany economy", "eu economy",
        "energy prices europe", "electricity prices europe", "europe recession",
        "ttf gas", "dutch gas", "nord stream", "gazprom", "european energy",
        "eu energy", "europe energy", "european utility",
    ],
    "EM Currency Pressure": [
        "emerging market", "em currency", "capital outflow", "dollar strength",
        "developing market", "em bonds", "fx reserves", "dollar index",
        "dxy", "strong dollar", "usd rally", "india rupee", "brazil real",
        "turkey lira", "peso", "rand", "ringgit", "baht", "rupiah",
    ],
}

# Geographic required terms per theme — article MUST contain at least one
THEME_GEO_REQUIRED = {
    "European Energy Crisis": [
        "europe", "european", "eu ", "ecb", "eurozone", "euro area",
        "germany", "france", "italy", "spain", "netherlands", "belgium",
        "lagarde", "ttf", "gazprom", "nord stream", "brussels",
    ],
    "China Economic Slowdown": [
        "china", "chinese", "beijing", "shanghai", "pboc", "yuan",
        "renminbi", "hong kong", "xi jinping", "caixin",
    ],
    "Federal Reserve Policy": [
        "federal reserve", "fed ", "powell", "fomc", "fed funds",
        "wall street", "us economy", "u.s.", "american economy",
    ],
}

# Lifestyle / off-topic publication signals — reject these regardless of keywords
LIFESTYLE_BLOCKLIST = [
    "elle magazine", "vogue", "interview with elle", "fashion week",
    "lifestyle", "red carpet", "celebrity", "pop culture",
    "drivers worried", "la drivers", "los angeles drivers",
    "petrol prices uk drivers", "motorists",  # local traffic news
    "energy secretary says", # US energy secretary != European energy crisis
]

# Source credibility tiers for ranking (higher = better)
SOURCE_TIER = {
    # Tier 1 — premium wire / financial press
    "reuters": 10, "bloomberg": 10, "financial post": 9, "ft.com": 10,
    "wsj": 10, "wall street journal": 10,
    # Tier 2 — quality broadcast / digital
    "cnbc": 8, "bbc": 8, "nytimes": 8, "economist": 9,
    # Tier 3 — central bank / regulatory (authoritative but slow)
    "federal reserve": 9, "ecb press": 9, "bank of japan": 9,
    "mas singapore": 9, "sec": 8, "imf": 8, "bis": 8,
    # Tier 4 — regional quality press
    "times of india": 6, "straits times": 6, "nikkei": 7, "scmp": 7,
    # Tier 5 — community / reddit
    "r/investing": 4, "r/economics": 4, "r/wallstreetbets": 3,
    # Tier 6 — unknown / unranked
    "_default": 5,
}

# Weighted bearish terms: (term, weight)
BEARISH_WEIGHTED = [
    # Market crashes — strongest signal
    ("crashes", 0.5), ("crash", 0.4), ("market crash", 0.6), ("dow crashes", 0.6),
    ("selloff", 0.4), ("sell-off", 0.4), ("plunge", 0.4), ("tumble", 0.35),
    ("slump", 0.3), ("rout", 0.4), ("meltdown", 0.5),
    ("bearish", 0.35), ("bear market", 0.5), ("downgrade", 0.3), ("downside", 0.2),
    # Inflation spike — bearish for consumers/equities
    ("quickest jump", 0.4), ("fastest rise", 0.4), ("prices surge", 0.4),
    ("inflation surge", 0.5), ("prices soar", 0.4), ("cost of living rises", 0.4),
    ("sticky inflation", 0.4), ("inflation sticky", 0.4),
    # Tariff / trade pain
    ("tariff", 0.25), ("tariffs", 0.25), ("trade war", 0.4),
    ("raised retail prices", 0.4), ("gradual raise", 0.3), ("consumer squeezed", 0.4),
    # Economic stress
    ("recession", 0.4), ("contraction", 0.35), ("slowdown", 0.25), ("stagflation", 0.5),
    ("crisis", 0.3), ("collapse", 0.4), ("default", 0.35), ("contagion", 0.4),
    # Negative momentum
    ("fall", 0.2), ("drop", 0.2), ("decline", 0.2), ("slide", 0.2),
    ("sink", 0.25), ("dip", 0.15), ("retreat", 0.2),
    # Risk language
    ("risk", 0.1), ("fear", 0.2), ("concern", 0.15), ("warn", 0.2),
    ("warning", 0.2), ("threat", 0.2), ("threatens", 0.25),
    ("volatile", 0.2), ("volatility", 0.2), ("uncertainty", 0.15),
    ("pressure", 0.15), ("stress", 0.2), ("squeeze", 0.2),
    # Conflict / macro shock
    ("war", 0.25), ("conflict", 0.2), ("sanction", 0.3), ("escalat", 0.25),
    ("looms", 0.25), ("roils", 0.3), ("disruption", 0.2), ("shortage", 0.25),
    # Rate pain
    ("hike", 0.25), ("tighten", 0.25), ("hawkish", 0.3), ("higher for longer", 0.4),
    ("overheat", 0.3), ("inflationary", 0.25),
]
BEARISH_WORDS = [w for w, _ in BEARISH_WEIGHTED]  # backward compat

BULLISH_WEIGHTED = [
    ("cut", 0.3), ("rate cut", 0.4), ("ease", 0.25), ("easing", 0.3),
    ("dovish", 0.35), ("pause", 0.2), ("pivot", 0.3), ("relief", 0.25),
    ("growth", 0.2), ("recovery", 0.3), ("rebound", 0.3), ("expansion", 0.25),
    ("resilient", 0.25), ("resilience", 0.25), ("strong", 0.2), ("robust", 0.2),
    ("beat expectations", 0.4), ("beats expectations", 0.4),
    ("trade surplus", 0.3), ("record exports", 0.35), ("record high", 0.3),
    ("rally", 0.3), ("gain", 0.2), ("gains", 0.2), ("advance", 0.2),
    ("outperform", 0.3), ("bullish", 0.35), ("upgrade", 0.3), ("optimism", 0.25),
    ("stabilise", 0.2), ("stabilize", 0.2), ("improve", 0.2), ("boost", 0.25),
    ("cooling", 0.3), ("moderat", 0.25),
    ("rebound", 0.3), ("lifted", 0.2), ("outperform", 0.3),
    # Mixed headlines: if "crash" is followed by "rebound/recovery" — net neutral, handled below
]
BULLISH_WORDS = [w for w, _ in BULLISH_WEIGHTED]  # backward compat

# ── Source quality control ───────────────────────────────────────────────────
# Whitelisted domains — professional, institutional-grade sources only
SOURCE_WHITELIST_DOMAINS = {
    # Wire services
    "reuters.com", "apnews.com", "bloomberg.com", "afp.com",
    # Financial press
    "wsj.com", "ft.com", "financialpost.com", "barrons.com",
    "marketwatch.com", "investing.com", "seekingalpha.com",
    "businessinsider.com", "fortune.com", "forbes.com",
    # Broadcast / digital
    "cnbc.com", "bbc.com", "theguardian.com", "nytimes.com",
    "washingtonpost.com", "economist.com",
    # Asia / regional quality press
    "straitstimes.com", "nikkei.com", "scmp.com", "thehindu.com",
    "timesofindia.com", "economictimes.indiatimes.com",
    # Commodity / energy
    "oilprice.com", "spglobal.com", "icis.com",
    # Official / institutional (always allow)
    "federalreserve.gov", "ecb.europa.eu", "boj.or.jp",
    "mas.gov.sg", "bankofengland.co.uk", "bis.org",
    "imf.org", "worldbank.org", "sec.gov", "cftc.gov",
    "europa.eu", "oecd.org",
    # Reddit (community signal — keep but tag)
    "reddit.com",
    # YouTube channels (Bloomberg, Reuters, CNBC official)
    "youtube.com",
}

# Known low-quality / partisan / tabloid domains — explicitly block
SOURCE_BLACKLIST_DOMAINS = {
    "thegatewaypundit.com", "breitbart.com", "infowars.com",
    "naturalnews.com", "zerohedge.com", "dailywire.com",
    "theepochtimes.com", "newsmax.com", "oann.com",
    "rt.com", "sputniknews.com", "tass.com",  # state propaganda
    "dailymail.co.uk", "thesun.co.uk", "nypost.com",  # tabloids
}

def is_allowed_source(url: str, source_name: str) -> bool:
    """Return True only for whitelisted institutional sources."""
    if not url:
        # No URL — allow central bank / regulatory RSS (trusted by source name)
        trusted_names = ["federal reserve", "ecb", "bank of japan", "mas",
                        "bank of england", "sec", "cftc", "bis", "imf",
                        "reuters", "bloomberg", "cnbc", "ft ", "bbc"]
        return any(t in source_name.lower() for t in trusted_names)

    url_lower = url.lower()

    # Block explicitly blacklisted domains first
    for blocked in SOURCE_BLACKLIST_DOMAINS:
        if blocked in url_lower:
            return False

    # Check whitelist
    for allowed in SOURCE_WHITELIST_DOMAINS:
        if allowed in url_lower:
            return True

    # For Reddit and YouTube (already in whitelist) always allow
    # For anything else — reject unknown sources
    return False

# ── Improved sentiment: sensationalist headline detection ─────────────────────
SENSATIONAL_BEARISH = [
    "betrayal", "tanks market", "market meltdown", "market crash", "economic collapse",
    "crisis deepens", "catastrophe", "disaster", "emergency", "alarming",
    "shocking", "explosive", "bombshell", "refuses", "wartime",
]

SOURCE_TYPE_MAP = {
    "Federal Reserve": "central_bank",
    "Federal Reserve Research": "central_bank",
    "ECB Press": "central_bank",
    "ECB Research": "central_bank",
    "Bank of Japan": "central_bank",
    "MAS Singapore": "central_bank",
    "Bank of England": "central_bank",
    "SEC Press Releases": "regulatory",
    "SEC Risk Alerts": "regulatory",
    "CFTC News": "regulatory",
    "BIS Research": "regulatory",
    "IMF News": "regulatory",
}

# Topics that are explicitly NOT macro-level — filter these out even if keywords partially match
NON_MACRO_BLOCKLIST = [
    # Healthcare / biotech
    "biotech", "clinical trial", "fda approval", "drug trial", "cgm", "medical device",
    "pharma", "therapeutics", "vaccine", "cancer", "diabetes", "oncology", "biopharma",
    # Individual company / earnings (micro)
    "earnings per share", "quarterly results", "product launch", "ceo resigns",
    "merger agreement", "acquisition deal", "ipo filing", "stock buyback",
    # Sports / entertainment
    "nba", "nfl", "fifa", "oscars", "grammy", "box office",
    # Tech products (not macro)
    "iphone", "android", "app store", "software update", "cybersecurity breach",
    # Real estate micro
    "home listing", "mortgage rate today", "zillow", "redfin",
    # Religion / culture / lifestyle — not macro
    "ramadan", "mosque", "church", "temple", "prayer", "pilgrimage", "mecca", "hajj",
    "eid", "diwali", "christmas", "easter", "hanukkah", "religious", "archbishop",
    "pope", "cardinal", "bishop", "imam", "rabbi", "sermon",
    # Human interest / non-financial
    "mark end of", "marks end of", "celebration", "festival", "parade",
    "wedding", "funeral", "obituary", "anniversary", "birthday",
    # Chip smuggling / tech crime (micro, not macro)
    "smuggling", "smuggled chips", "charged with sending", "chip export violation",
    "smci", "super micro co-founder", "export control violation",
    # Pharma / healthcare in China context
    "weight-loss drug", "weight loss drug", "obesity drug", "glp-1",
    "eli lilly china", "novo nordisk china", "drug race",
    "courts eli lilly", "courts novo", "pharma china deal",
    # Crime / courts (unless financial crime)
    "murder", "shooting", "stabbing", "arrested for", "convicted of",
    "sentenced to", "pleaded guilty to", "assault",
    # Science / environment (unless macro-relevant)
    "climate change protest", "earthquake", "hurricane", "tornado", "wildfire",
    "asteroid", "space mission", "nasa", "species discovered",
    # Sports
    "world cup", "olympics", "championship", "tournament", "league title",
    "match result", "grand prix", "formula one race",
]

# Require these minimum scores per theme to avoid weak matches
# Title match = 3pts, body match = 1pt — score of 3 means at least 1 title keyword hit
THEME_MIN_SCORES = {
    "Federal Reserve Policy": 3,
    "US Inflation": 3,
    "China Economic Slowdown": 3,
    "European Energy Crisis": 3,
    "EM Currency Pressure": 3,
}

def classify_theme(title: str, content: str) -> str:
    title_lower = title.lower()
    text = (title + " " + (content or "")).lower()

    # Reject non-macro content
    for blocked in NON_MACRO_BLOCKLIST:
        if blocked in title_lower:
            return "Other"

    # Reject lifestyle / off-topic content regardless of keywords
    for blocked in LIFESTYLE_BLOCKLIST:
        if blocked in text:
            return "Other"

    scores = {theme: 0 for theme in THEME_KEYWORDS}
    for theme, keywords in THEME_KEYWORDS.items():
        for kw in keywords:
            if kw in text:
                scores[theme] += 3 if kw in title_lower else 1

    best = max(scores, key=lambda t: scores[t])
    min_score = THEME_MIN_SCORES.get(best, 2)

    if scores[best] < min_score:
        return "Other"

    title_keywords = [kw for kw in THEME_KEYWORDS[best] if kw in title_lower and len(kw) >= 4]
    content_keywords = [kw for kw in THEME_KEYWORDS[best] if kw in text and len(kw) >= 5]
    if not title_keywords and len(content_keywords) < 2:
        return "Other"

    # Geographic constraint — article must contain at least one required geo term
    if best in THEME_GEO_REQUIRED:
        geo_terms = THEME_GEO_REQUIRED[best]
        if not any(g in text for g in geo_terms):
            return "Other"

    # China-specific macro quality gate — must contain at least one macro-level indicator
    # Prevents micro/corporate articles from matching on just "china" + another keyword
    if best == "China Economic Slowdown":
        china_macro_indicators = [
            "gdp", "growth", "economy", "slowdown", "recession", "stimulus",
            "monetary", "fiscal", "trade", "export", "import", "yuan", "renminbi",
            "inflation", "deflation", "pmi", "manufacturing", "consumption",
            "property market", "real estate", "unemployment", "population",
            "pboc", "rate", "tariff", "surplus", "deficit", "supply chain",
            "electric vehicle", "semiconductor", "demographic",
        ]
        if not any(ind in text for ind in china_macro_indicators):
            return "Other"

    return best

def score_sentiment(title: str, content: str) -> float:
    title_lower = title.lower()
    text = (title + " " + (content or "")).lower()

    # Use weighted terms — title hits score 2x content hits
    score = 0.0
    for term, weight in BEARISH_WEIGHTED:
        if term in title_lower:
            score -= weight * 2
        elif term in text:
            score -= weight

    for term, weight in BULLISH_WEIGHTED:
        if term in title_lower:
            score += weight * 2
        elif term in text:
            score += weight

    # Sensationalist headlines
    score += sum(-0.4 for w in SENSATIONAL_BEARISH if w in title_lower)

    # Geopolitical risk in title
    geo_risk = ["crashes", "war", "conflict", "blitz", "lawfare", "dominance",
                "missile", "nuclear", "aggression", "creeping", "rivalry"]
    score += sum(-0.3 for w in geo_risk if w in title_lower)

    # Market direction phrases — explicitly bearish
    bearish_phrases = [
        "ends down", "ends lower", "falls lower", "closes lower", "closes down",
        "no rate cuts", "rate cuts before 2027", "no cuts before",
        "sells off", "drops sharply", "plunges", "tumbles",
        "deep uncertainty", "doesn't know what's going on",
    ]
    score += sum(-0.4 for p in bearish_phrases if p in text)

    # "Bullish" keyword override — if title says "ends down/lower", suppress bullish score
    if any(p in title_lower for p in ["ends down", "ends lower", "closes down", "falls"]):
        score = min(score, -0.2)  # force at least slightly bearish

    # Inflation spike phrases — bearish regardless of other signals
    inflation_spike = ["quickest jump", "fastest rise", "prices surge", "prices soar",
                       "highest in", "multi-year high", "decades high"]
    score += sum(-0.4 for w in inflation_spike if w in text)

    # Mixed headline penalty: crash + rebound = less bearish
    if "crash" in title_lower and any(w in title_lower for w in ["rebound", "recovery", "outperform"]):
        score += 0.2  # partially offset

    return max(-1.0, min(1.0, round(score, 2)))

import re as _re
from difflib import SequenceMatcher

def normalise_title(title: str) -> str:
    """Strip punctuation/case for fuzzy dedup matching."""
    return _re.sub(r"[^a-z0-9 ]", "", title.lower()).strip()

def title_similarity(a: str, b: str) -> float:
    """Return 0-1 similarity score between two titles."""
    return SequenceMatcher(None, normalise_title(a), normalise_title(b)).ratio()

def get_source_tier(source: str) -> int:
    """Return credibility tier score for a source (higher = better)."""
    s = (source or "").lower()
    for name, tier in SOURCE_TIER.items():
        if name in s:
            return tier
    return SOURCE_TIER["_default"]

def levenshtein_similarity(s1: str, s2: str) -> float:
    """Returns 0.0 (totally different) to 1.0 (identical) similarity score."""
    if not s1 or not s2:
        return 0.0
    # Use the shorter string length as cap
    m, n = len(s1), len(s2)
    if abs(m - n) / max(m, n) > 0.5:
        return 0.0  # Length differs too much — fast reject
    dp = list(range(n + 1))
    for i in range(1, m + 1):
        prev = dp[0]
        dp[0] = i
        for j in range(1, n + 1):
            temp = dp[j]
            if s1[i-1] == s2[j-1]:
                dp[j] = prev
            else:
                dp[j] = 1 + min(prev, dp[j], dp[j-1])
            prev = temp
    distance = dp[n]
    return 1.0 - distance / max(m, n)

def get_source_tier(source: str) -> int:
    """Return credibility tier score for a source name."""
    s = source.lower()
    for key, tier in SOURCE_TIER.items():
        if key in s:
            return tier
    return SOURCE_TIER["_default"]

def save_article(db: Session, title: str, content: str, source: str,
                 url: str, published_at, source_type: str = "news") -> bool:
    if not title or title == "[Removed]" or len(title) < 10:
        return False

    # Source quality gate — reject blacklisted/unknown domains
    if source_type not in ("central_bank", "regulatory"):
        if not is_allowed_source(url or "", source or ""):
            return False

    theme_name = classify_theme(title, content or "")

    # Drop articles that dont match any macro theme — keeps feed clean and relevant
    if theme_name == "Other":
        return False

    # Hard dedup on URL
    if url and db.query(Article).filter(Article.url == url).first():
        return False

    # Exact title dedup (global — across all themes)
    if db.query(Article).filter(Article.title == title).first():
        return False

    # Fuzzy title dedup using Levenshtein — catches near-duplicate headlines
    norm = normalise_title(title)
    # Fetch recent titles globally (not just same theme) for comparison
    recent_titles = db.query(Article.title).order_by(Article.id.desc()).limit(500).all()
    for (existing_title,) in recent_titles:
        sim = levenshtein_similarity(norm, normalise_title(existing_title))
        if sim > 0.75:  # 75% similarity = near-duplicate (catches title prefix variations)
            return False

    sentiment, sent_method = finbert_score_sync(title, content or "")
    tier = get_source_tier(source)

    db.add(Article(
        title=title, content=content, source=f"[{source_type.upper()}] {source}",
        url=url, published_at=published_at,
        theme=theme_name, sentiment=sentiment, source_tier=tier,
    ))

    # Safe upsert — never creates duplicate theme rows even under parallel load
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from app.models import Theme as ThemeModel
    stmt = pg_insert(ThemeModel.__table__).values(
        name=theme_name, article_count=1, trend_score=0, status="neutral"
    ).on_conflict_do_update(
        index_elements=["name"],
        set_={"article_count": ThemeModel.__table__.c.article_count + 1}
    )
    db.execute(stmt)
    return True

# ── Parser helpers ────────────────────────────────────────────────────────────
def parse_rss_items(xml_text: str, source_name: str, source_type: str, db: Session, max_items: int = 20) -> int:
    saved = 0
    try:
        root = ET.fromstring(xml_text)
        ns   = {"atom": "http://www.w3.org/2005/Atom"}
        items = root.findall(".//item") or root.findall(".//atom:entry", ns)
        for item in items[:max_items]:
            title = (
                getattr(item.find("title"), "text", "") or
                getattr(item.find("atom:title", ns), "text", "") or ""
            ).strip()
            link = (
                getattr(item.find("link"), "text", "") or
                (item.find("atom:link", ns) or {}).get("href", "") or ""  # type: ignore
            ).strip()
            desc = (
                getattr(item.find("description"), "text", "") or
                getattr(item.find("atom:summary", ns), "text", "") or
                getattr(item.find("atom:content", ns), "text", "") or ""
            ).strip()
            pub  = (
                getattr(item.find("pubDate"), "text", "") or
                getattr(item.find("atom:updated", ns), "text", "") or
                datetime.now(timezone.utc)
            )
            # Central bank & regulatory: store regardless of theme match — always relevant
            if source_type in ("central_bank", "regulatory"):
                if save_article(db, title, desc, source_name, link, pub, source_type):
                    saved += 1
            else:
                theme = classify_theme(title, desc)
                if theme != "Other":
                    if save_article(db, title, desc, source_name, link, pub, source_type):
                        saved += 1
    except Exception:
        pass
    return saved

# ── Source 1: NewsAPI ─────────────────────────────────────────────────────────
async def fetch_from_newsapi(db: Session) -> int:
    api_key = os.getenv("NEWS_API_KEY")
    if not api_key:
        return 0

    async def _fetch(client: httpx.AsyncClient, query: str) -> list:
        try:
            r = await client.get("https://newsapi.org/v2/everything",
                params={"q": query, "sortBy": "publishedAt", "pageSize": 10,
                        "language": "en", "apiKey": api_key}, timeout=10)
            return r.json().get("articles", []) if r.status_code == 200 else []
        except Exception:
            return []

    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(*[_fetch(client, q) for q in MACRO_QUERIES])

    saved = 0
    for articles in results:
        for a in articles:
            if save_article(db, a.get("title",""), a.get("description",""),
                           a.get("source",{}).get("name",""), a.get("url",""),
                           a.get("publishedAt"), "news"):
                saved += 1
    return saved

# ── Source 2: General RSS ─────────────────────────────────────────────────────
async def fetch_from_rss(db: Session) -> int:
    async def _fetch(client: httpx.AsyncClient, name: str, url: str) -> int:
        try:
            r = await client.get(url, timeout=10)
            return parse_rss_items(r.text, name, "news", db) if r.status_code == 200 else 0
        except Exception:
            return 0

    async with httpx.AsyncClient(follow_redirects=True) as client:
        counts = await asyncio.gather(*[_fetch(client, n, u) for n, u in RSS_FEEDS])
    return sum(counts)

# ── Source 3: Central bank RSS ────────────────────────────────────────────────
async def fetch_from_central_banks(db: Session) -> int:
    async def _fetch(client: httpx.AsyncClient, name: str, url: str) -> int:
        try:
            r = await client.get(url, timeout=10)
            return parse_rss_items(r.text, name, "central_bank", db, max_items=10) if r.status_code == 200 else 0
        except Exception:
            return 0

    async with httpx.AsyncClient(follow_redirects=True) as client:
        counts = await asyncio.gather(*[_fetch(client, n, u) for n, u in CENTRAL_BANK_FEEDS])
    return sum(counts)

# ── Source 4: Regulatory RSS ──────────────────────────────────────────────────
async def fetch_from_regulatory(db: Session) -> int:
    async def _fetch(client: httpx.AsyncClient, name: str, url: str) -> int:
        try:
            r = await client.get(url, timeout=10)
            return parse_rss_items(r.text, name, "regulatory", db, max_items=10) if r.status_code == 200 else 0
        except Exception:
            return 0

    async with httpx.AsyncClient(follow_redirects=True) as client:
        counts = await asyncio.gather(*[_fetch(client, n, u) for n, u in REGULATORY_FEEDS])
    return sum(counts)

# ── Source 5: Reddit ──────────────────────────────────────────────────────────
async def fetch_from_reddit(db: Session) -> int:
    headers = {"User-Agent": "MacroTracker/1.0 (hackathon project)"}
    saved   = 0

    async def _fetch(client: httpx.AsyncClient, name: str, url: str) -> int:
        count = 0
        try:
            r = await client.get(url, timeout=10)
            if r.status_code != 200:
                return 0
            posts = r.json().get("data", {}).get("children", [])
            for post in posts:
                d = post.get("data", {})
                title    = d.get("title", "")
                selftext = d.get("selftext", "")[:500]
                link     = f"https://reddit.com{d.get('permalink','')}"
                score    = d.get("score", 0)
                # Only keep posts with some engagement
                if score < 10:
                    continue
                pub = datetime.fromtimestamp(d.get("created_utc", 0), tz=timezone.utc)
                if save_article(db, title, f"[Reddit {name} | {score} upvotes] {selftext}",
                               name, link, pub, "community"):
                    count += 1
        except Exception:
            pass
        return count

    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        counts = await asyncio.gather(*[_fetch(client, n, u) for n, u in REDDIT_SUBS])
    return sum(counts)

# ── Source 6: YouTube ─────────────────────────────────────────────────────────
async def fetch_from_youtube(db: Session) -> int:
    api_key = os.getenv("YOUTUBE_API_KEY")
    if not api_key:
        return 0

    saved = 0
    async with httpx.AsyncClient() as client:
        for channel_name, channel_id in YOUTUBE_CHANNELS:
            try:
                r = await client.get(
                    "https://www.googleapis.com/youtube/v3/search",
                    params={
                        "key": api_key, "channelId": channel_id,
                        "part": "snippet", "order": "date",
                        "maxResults": 10, "type": "video",
                        "relevanceLanguage": "en",
                    },
                    timeout=10,
                )
                if r.status_code != 200:
                    continue

                for item in r.json().get("items", []):
                    snippet = item.get("snippet", {})
                    title   = snippet.get("title", "")
                    desc    = snippet.get("description", "")[:300]
                    vid_id  = item.get("id", {}).get("videoId", "")
                    url     = f"https://youtube.com/watch?v={vid_id}"
                    pub     = snippet.get("publishedAt", datetime.now(timezone.utc))

                    theme = classify_theme(title, desc)
                    if theme != "Other":
                        if save_article(db, f"[VIDEO] {title}", desc,
                                       channel_name, url, pub, "video"):
                            saved += 1
            except Exception:
                continue
    return saved

# ── Source 7: GNews (optional) ────────────────────────────────────────────────
async def fetch_from_gnews(db: Session) -> int:
    api_key = os.getenv("GNEWS_API_KEY")
    if not api_key:
        return 0
    saved = 0
    async with httpx.AsyncClient() as client:
        for query in ["inflation economy", "central bank rates", "emerging markets", "china economy"]:
            try:
                r = await client.get("https://gnews.io/api/v4/search",
                    params={"q": query, "token": api_key, "lang": "en", "max": 10}, timeout=10)
                if r.status_code == 200:
                    for a in r.json().get("articles", []):
                        if save_article(db, a.get("title",""), a.get("description",""),
                                       a.get("source",{}).get("name","GNews"),
                                       a.get("url",""), a.get("publishedAt"), "news"):
                            saved += 1
            except Exception:
                continue
    return saved

# ── Master ingestion ──────────────────────────────────────────────────────────
async def fetch_and_store_news(db: Session):
    # Run all sources in parallel
    results = await asyncio.gather(
        fetch_from_newsapi(db),
        fetch_from_rss(db),
        fetch_from_central_banks(db),
        fetch_from_regulatory(db),
        fetch_from_reddit(db),
        fetch_from_youtube(db),
        fetch_from_gnews(db),
    )

    labels = ["NewsAPI", "RSS", "Central Banks", "Regulatory", "Reddit", "YouTube", "GNews"]
    db.commit()

    total = sum(results)
    breakdown = {labels[i]: results[i] for i in range(len(labels))}
    print(f"Ingested {total} new articles: {breakdown}")

    from app.trend_engine import recalculate_all_themes
    recalculate_all_themes(db)
    return breakdown

@router.post("/ingest")
async def ingest_news(background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """
    Multi-source ingestion across 7 source types:
    - NewsAPI:       15 queries × 10 = ~150 articles
    - RSS feeds:     6 outlets × 20  = ~120 articles
    - Central Banks: Fed, ECB, BoJ, MAS, BoE speeches & press releases
    - Regulatory:    SEC, CFTC, BIS, IMF announcements
    - Reddit:        r/investing, r/economics, r/wallstreetbets, r/finance
    - YouTube:       Bloomberg, CNBC, Reuters, FT (requires YOUTUBE_API_KEY)
    - GNews:         Optional extra source (requires GNEWS_API_KEY)
    All run in parallel. HOT/COOL Bollinger Band recalculation runs after.
    """
    background_tasks.add_task(fetch_and_store_news, db)
    return {
        "message": "Multi-source ingestion started across 7 source types.",
        "sources": {
            "NewsAPI":       "~150 articles (requires NEWS_API_KEY)",
            "RSS":           "~120 articles (free, no key)",
            "Central Banks": "Fed + ECB + BoJ + MAS + BoE (free, no key)",
            "Regulatory":    "SEC + CFTC + BIS + IMF (free, no key)",
            "Reddit":        "r/investing + r/economics + r/wallstreetbets (free, no key)",
            "YouTube":       "Bloomberg + CNBC + Reuters + FT (requires YOUTUBE_API_KEY)",
            "GNews":         "Optional (requires GNEWS_API_KEY)",
        }
    }

@router.post("/recalculate")
def recalculate_trends(db: Session = Depends(get_db)):
    from app.trend_engine import recalculate_all_themes
    results = recalculate_all_themes(db)
    return {"recalculated": len(results), "themes": results}

@router.delete("/theme/{theme_name}")
def delete_theme(theme_name: str, db: Session = Depends(get_db)):
    """Delete a theme and all its articles from the database."""
    from app.models import Theme as ThemeModel, RiskImplication
    from sqlalchemy import text
    db.query(Article).filter(Article.theme == theme_name).delete()
    db.query(RiskImplication).filter(
        RiskImplication.theme_id.in_(
            db.query(ThemeModel.id).filter(ThemeModel.name == theme_name)
        )
    ).delete(synchronize_session=False)
    deleted = db.query(ThemeModel).filter(ThemeModel.name == theme_name).delete()
    db.commit()
    return {"deleted": deleted > 0, "theme": theme_name}

@router.post("/rescore")
def rescore_all_articles(db: Session = Depends(get_db)):
    """Re-score AND re-classify all existing articles with latest keyword/sentiment lists.
    Call after updating THEME_KEYWORDS, BEARISH_WORDS, or BULLISH_WORDS."""
    from app.models import Article as ArticleModel
    articles = db.query(ArticleModel).all()
    removed = 0
    rescored = 0
    for a in articles:
        new_theme = classify_theme(a.title or "", a.content or "")
        a.sentiment, _ = finbert_score_sync(a.title or "", a.content or "")
        if new_theme == "Other":
            db.delete(a)
            removed += 1
        else:
            a.theme = new_theme
            rescored += 1
    db.commit()

    # Recalculate HOT/COOL with updated classifications
    from app.trend_engine import recalculate_all_themes
    recalculate_all_themes(db)

    return {
        "rescored": rescored,
        "removed_noise": removed,
        "message": f"Re-classified {rescored} articles, removed {removed} off-topic articles"
    }
