# MacroSight news.py v3 — fentanyl/shunto/sensex keywords — 2026-03-22
import os, httpx, asyncio, xml.etree.ElementTree as ET
from app.sentiment_engine import finbert_score, finbert_score_sync, get_sentiment_method
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, BackgroundTasks
from sqlalchemy.orm import Session
from app.database import get_db, SessionLocal
from app.models import Article, Theme
from app.security import require_admin_key

router = APIRouter()

# ── NewsAPI queries ────────────────────────────────────────────────────────────
MACRO_QUERIES = [
    # US Inflation
    "inflation CPI consumer price index",
    "core PCE price index federal reserve",
    "US inflation data economic",
    "tariffs inflation retail prices consumers",
    "producer price index PPI wholesale",
    "wage inflation labor market costs",
    # Federal Reserve Policy
    "Federal Reserve interest rates Powell",
    "FOMC meeting monetary policy decision",
    "fed rate hike cut basis points",
    "Fed rate cut 2025 2026 expectations",
    "Powell testimony Congress economy",
    "quantitative tightening balance sheet fed",

    # US Tariffs & Trade War
    "Trump tariffs trade war 2026",
    "US China trade tariffs escalation",
    "import tariffs inflation economy",
    "trade war supply chain impact",
    "reciprocal tariffs US trade policy",
    "tariffs manufacturing exports jobs",
    "US trade deficit tariffs",
    "China retaliation tariffs exports",
    "steel aluminum auto tariffs",
    "trade war global economy recession",
    "export controls semiconductors China",
    "tariffs consumer prices inflation",
    "US China trade export controls",
    "tariffs protectionism USTR",
    "supply chain decoupling de-risking",
    # Japan BoJ Policy
    "Bank of Japan rate hike policy",
    "yen carry trade unwind 2026",
    "Japan yield curve control BoJ",
    "Japanese yen dollar exchange rate",
    "BoJ monetary policy normalisation",
    "Japan inflation wages Ueda",
    "JGB yield bond market Japan",
    "yen strengthens weakens dollar",
    "Japan economy GDP growth",
    "Bank of Japan Ueda policy",
    "JGB yield negative interest rates",
    "yen intervention FX BOJ",
    # Southeast Asia Capital Flows
    "Vietnam manufacturing investment economy",
    "Indonesia economy investment growth",
    "India manufacturing China alternative",
    "ASEAN investment capital flows",
    "Southeast Asia supply chain relocation",
    "China plus one strategy Asia",
    "Singapore economy investment hub",
    "Malaysia Thailand Philippines economy",
    "ASEAN foreign direct investment",
    "emerging Asia capital outflows",
    "Southeast Asia foreign funds equities",
    # Cross-theme macro
    "oil price shock global economy",
    "global recession risk 2026",
    "central bank policy rates global",
    "geopolitical risk markets economy",
    # Blockchain & Digital Assets — expanded queries
    "bitcoin price market 2026",
    "bitcoin rally crash selloff",
    "crypto regulation SEC CFTC policy",
    "bitcoin ETF institutional adoption blackrock",
    "cryptocurrency market digital assets",
    "stablecoin CBDC digital currency regulation",
    "bitcoin halving mining market",
    "ethereum crypto defi market",
    "crypto market risk sentiment",
    "bitcoin inflation hedge dollar",
    "crypto exchange coinbase binance market",
    "bitcoin strategic reserve policy",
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

# ── Regional RSS feeds (free, no API key) ────────────────────────────────────
REGIONAL_RSS_FEEDS = [
    # Asia-Pacific — covers Japan, SEA, China
    ("Nikkei Asia",          "https://asia.nikkei.com/rss/feed/nar"),
    ("SCMP Business",        "https://www.scmp.com/rss/91/feed"),
    ("Straits Times Biz",    "https://www.straitstimes.com/news/business/rss.xml"),
    ("Channel News Asia",    "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6511"),
    # Japan specific
    ("Reuters Asia",         "https://feeds.reuters.com/reuters/AsianBusinessNews"),
    # Global trade news
    ("Reuters Global",       "https://feeds.reuters.com/reuters/GlobalBusinessNews"),
    ("Reuters Trade",        "https://feeds.reuters.com/reuters/USBusinessNews"),
]

# ── Crypto / Blockchain RSS feeds (free, no API key) ─────────────────────────
CRYPTO_RSS_FEEDS = [
    ("CoinDesk",          "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph",     "https://cointelegraph.com/rss"),
    ("Bitcoin Magazine",  "https://bitcoinmagazine.com/feed"),
    ("The Block",         "https://www.theblock.co/rss.xml"),
    ("Decrypt",           "https://decrypt.co/feed"),
    ("CryptoSlate",       "https://cryptoslate.com/feed/"),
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
    # Crypto communities
    ("r/Bitcoin",         "https://www.reddit.com/r/Bitcoin/top.json?limit=25&t=day"),
    ("r/CryptoCurrency",  "https://www.reddit.com/r/CryptoCurrency/top.json?limit=25&t=day"),
    ("r/ethereum",        "https://www.reddit.com/r/ethereum/top.json?limit=25&t=day"),
    # Finance-focused communities only — avoid war/politics flooding
    ("r/IndiaInvestments",   "https://www.reddit.com/r/IndiaInvestments/top.json?limit=25&t=day"),
    ("r/JapanFinance",       "https://www.reddit.com/r/japanfinance/top.json?limit=25&t=day"),
    ("r/AsiaMarkets",        "https://www.reddit.com/r/AsianFinance/top.json?limit=25&t=day"),
]

# ── YouTube channels (requires YOUTUBE_API_KEY) ───────────────────────────────
YOUTUBE_CHANNELS = [
    ("Bloomberg Television", "UCIALMKvObZNtJ6AmdCLP7Lg"),
    ("CNBC Television",      "UCvJJ_dzjViJCoLf5uKUTwoA"),
    ("Reuters",              "UChqUTb7kYRX8-EiaN3XFrSQ"),
    ("Financial Times",      "UCwP4gHMgOe5BPAOwONHs8wg"),
    # Crypto channels
    ("Coindesk TV",          "UCmerZ7sGmMrunOH5lXLFMxg"),
    ("Bloomberg Crypto",     "UCIALMKvObZNtJ6AmdCLP7Lg"),
]

# ── Theme classifier ──────────────────────────────────────────────────────────
THEME_KEYWORDS = {
    "US Inflation": [
        # Core inflation measures
        "inflation", "cpi", "pce", "consumer price", "price index",
        "core inflation", "headline inflation", "inflation rate",
        "cost of living", "purchasing power", "real wages",
        # Price movements
        "prices rose", "prices fell", "prices surge", "prices soar",
        "price pressures", "price stability", "price shock",
        "producer price", "ppi", "import prices", "export prices",
        # Wage & labour inflation
        "wage growth", "wage inflation", "labour costs", "labor costs",
        "wage spiral", "unit labour cost",
        # Supply side inflation
        "supply shock", "bottleneck",
        "energy prices", "food prices", "commodity prices",
        "oil prices", "gas prices", "fuel costs",
        # Oil shock / war economic impact on consumers
        "oil shock", "gas budget", "draining your wallet",
        "hitting your wallet", "price at the pump", "gasoline prices",
        "oil price spike", "energy costs rise",
        # Deflation signals
        "deflation", "disinflation", "falling prices", "price decline",
        # Fed inflation targets
        "2% target", "inflation target", "price stability mandate",
        "above target", "below target", "transitory inflation",
        "oil volatility", "oil prices rise", "oil prices fall", "crude oil",
    ],
    "Federal Reserve Policy": [
        # Key people & institutions
        "federal reserve", "fed ", "powell", "jerome powell",
        "fomc", "federal open market", "federal open market committee",
        "yellen", "waller", "jefferson", "fed governor", "fed chair",
        # Rate actions
        "rate hike", "rate cut", "rate decision", "interest rate",
        "basis points", "bps", "rate pause", "rate hold",
        "tightening cycle", "easing cycle", "rate path",
        "terminal rate", "neutral rate", "fed funds rate",
        # Policy tools
        "monetary policy", "quantitative tightening", "qt",
        "quantitative easing", "qe", "balance sheet",
        "forward guidance", "dot plot", "fed minutes",
        "open market operations", "discount rate",
        # Market expectations
        "rate expectations", "pivot", "soft landing", "hard landing",
        "higher for longer", "no cuts", "rate cuts 2026",
        # Global central bank (ECB/BoE/SNB cover global rate cycle)
        "ecb", "lagarde", "european central bank", "bank of england",
        "monetary policy statement", "governing council",
        "central bank rate", "central bank decision",
        "swiss national bank", "snb rate",
        "rate decision", "rate meeting",
        # Economic context
        "us economy", "american economy", "wall street",
        "unemployment mandate", "dual mandate", "full employment",
        "beige book", "feds paper", "monetary policy exposure",
        "manufacturing pmi", "flash pmi", "services pmi", "composite pmi",
    ],
    "US Tariffs & Trade War": [
        "tariff", "tariffs", "trade war", "protectionism",
        "export control", "export controls",
        "trade deficit", "wto dispute", "section 301",
        "trade sanction", "trade sanctions",
        "decoupling", "de-risking", "reshoring",
        "friendshoring", "nearshoring", "ustr",
        "import duty", "trade barrier", "trade restriction",
        "chip ban", "semiconductor ban",
        "retaliatory tariff", "reciprocal tariff",
        "trade conflict", "trade dispute",
        "us china trade", "china tariffs",
        "trump tariff", "trump trade", "trade policy",
        "tariff escalation", "section 232",
        "supply chain disruption", "supply chain shift",
        "steel tariff", "aluminum tariff", "auto tariff",
        "manufacturing reshoring",
        # Au Myat additions — levies, duties, friction language
        "levy", "levies", "trade levy", "trade levies",
        "customs tariff", "border tax", "import tax",
        "trade friction", "trade pressure", "trade retaliation",
        "trade escalation", "tariff war", "tariff hike",
        "tariff pause", "tariff exemption", "tariff truce",
        "trade ceasefire", "trade deal", "trade agreement",
        "trade representative", "trade ambassador",
        "market access", "trade imbalance",
        "trade weaponization", "economic coercion",
        "fentanyl tariff", "fentanyl levy",
        "eu tariffs", "europe tariffs", "canada tariffs",
        "mexico tariffs", "steel levy", "aluminum levy",
        "vehicle tariff", "ev tariff",
        "chips act", "export restriction", "entity list",
        "huawei ban", "tiktok ban",
        "made in america", "buy american",
        "onshoring", "domestic manufacturing push",
        # Trade route / oil
        "strait of hormuz", "hormuz", "oil blockade",
        "trade route", "shipping disruption", "tanker",
        "oil supply", "energy supply disruption",
        "board of trade", "trade ties", "trade relations", "trade talks",
    ],
    "Blockchain & Digital Assets": [
        # Core identifiers
        "bitcoin", "btc", "ethereum", "eth", "crypto", "cryptocurrency",
        "cryptocurrencies", "blockchain", "digital asset", "digital assets",
        "digital currency", "virtual currency",
        # Specific coins/tokens
        "solana", "sol", "ripple", "xrp", "cardano", "ada",
        "polygon", "matic", "chainlink", "link", "avalanche",
        "altcoin", "altcoins", "token", "coin",
        # ETF & institutional
        "bitcoin etf", "crypto etf", "spot bitcoin etf",
        "grayscale", "blackrock bitcoin", "fidelity bitcoin",
        "institutional crypto", "crypto adoption", "bitcoin adoption",
        # Regulation
        "crypto regulation", "crypto regulatory", "sec crypto", "cftc crypto",
        "crypto collateral", "crypto as collateral",
        "crypto ban", "crypto crackdown", "sec enforcement",
        "bitcoin legal tender", "crypto tax", "crypto compliance",
        "crypto framework", "tokenized securities",
        "digital euro", "digital dollar", "digital renminbi",
        # Stablecoin & cbdc
        "stablecoin", "stablecoins", "usdt", "usdc", "tether",
        "cbdc", "central bank digital currency",
        # DeFi & Web3
        "defi", "decentralized finance", "web3",
        "crypto lending", "crypto staking", "yield farming",
        "onchain", "on-chain", "smart contract",
        # Market action
        "bitcoin price", "crypto price", "bitcoin rally", "crypto rally",
        "bitcoin crash", "crypto crash", "bitcoin halving", "halving",
        "bitcoin dominance", "crypto selloff", "crypto winter",
        "crypto market", "prediction market",
        # Mining
        "bitcoin mining", "crypto mining", "hash rate", "cloud mining",
        # Companies/exchanges
        "coinbase", "binance", "kraken", "gemini", "coindesk",
        "cointelegraph", "microstrategy", "bitmine",
        "crypto exchange", "crypto platform",
        # General financial crypto
        "bitcoin treasury", "corporate bitcoin", "bitcoin reserve",
        "strategic bitcoin", "kalshi", "hyperliquid",
    ],
    "Japan Yield Curve Control & BoJ Policy": [
        # Core identifiers
        "bank of japan", "boj", "ueda", "kazuo ueda",
        "yen", "jpy", "nikkei", "topix", "jgb",
        # Current policy cycle
        "yield curve control", "ycc",
        "boj rate", "boj hike", "boj policy", "boj meeting",
        "boj rate decision", "boj holds", "boj raises", "boj cuts",
        "boj governor", "boj statement",
        "negative interest rate", "nirp",
        "japan interest rate", "japanese rates",
        "boj exit", "policy normalisation",
        "japan normalisation", "japan rate normalisation",
        "japan rate rise", "japan rate increase",
        "ultra-loose policy", "negative rate exit",
        # JGB market
        "japanese government bond", "jgb yield", "japan bond",
        "jgb sell", "jgb buy", "japan bond yield",
        "10-year jgb", "30-year jgb", "jgb auction",
        "japan yield", "bond yield japan",
        # Carry trade — very active in 2026
        "yen carry trade", "carry trade unwind", "carry trade",
        "yen carry", "carry trade unwinding",
        "short yen trade", "yen volatility",
        "yen safe haven", "risk-off yen",
        "short yen", "yen strengthens", "yen weakens",
        "yen rally", "yen depreciation", "yen appreciation",
        "dollar yen", "usd jpy", "usdjpy",
        "yen intervention", "japan intervenes",
        "140 yen", "150 yen", "145 yen",
        # Japan macro
        "japan inflation", "japan gdp", "japan economy",
        "japan wages", "japan wage growth", "japan real wages",
        "japan core inflation", "japan cpi data",
        "spring wage talks", "shunto", "shunto wage",
        "japan gdp data", "japan growth data",
        "japan pmi", "japan tankan",
        "japan household spending", "japan retail sales",
        "japan cpi", "japanese stocks", "japanese investors",
        # Global spillover
        "japan repatriation", "japan repatriation flows",
        "japan selling treasuries", "japanese life insurers",
        "carry trade global", "yen unwinding markets",
    ],
    "Southeast Asia Capital Flows": [
        # Core ASEAN
        "vietnam", "indonesia", "asean",
        "jakarta", "hanoi",
        "asean markets", "asean stocks", "asean bonds",
        "sea markets", "southeast asian markets",
        "emerging asia", "asia ex-japan", "asia pacific markets",
        # India — huge FDI story right now
        "india fdi", "india foreign investment",
        "india capex", "india infrastructure investment",
        "india supply chain", "india manufacturing boom",
        "china plus one india", "apple india", "samsung india",
        "india stock market", "sensex", "nifty",
        "rbi", "reserve bank of india", "india rates",
        "india rupee", "rupee", "inr",
        "india manufacturing", "india investment",
        "india gdp", "india economy", "india growth",
        "china plus one", "make in india",
        # Vietnam
        "vietnam fdi", "vietnam factory", "vietnam exports",
        "vietnam manufacturing", "vietnam economy",
        "dong currency", "vietnam dong",
        # Indonesia
        "indonesia fdi", "indonesia investment",
        "bank indonesia", "bi rate",
        "indonesia rupiah", "rupiah",
        "indonesia nickel", "indonesia commodity",
        # Malaysia
        "bank negara", "bnm rate", "malaysia ringgit",
        "klci", "malaysia investment",
        "malaysia economy", "ringgit",
        # Thailand & Philippines
        "thailand economy", "thailand investment", "baht",
        "philippines economy", "philippines investment",
        # Singapore
        "mas rate", "mas monetary", "singapore dollar",
        "sgd", "singapore gdp", "singapore inflation",
        "singapore manufacturing", "singapore trade",
        "singapore economy", "singapore growth",
        # Regional flow language
        "fund flows asia", "foreign buying asia",
        "outflows asia", "inflows asia",
        "asia etf", "asia fund",
        "regional currency", "asian currency basket",
        "dollar strength asia", "asia fx",
        "china alternatives", "diversify away china",
        "de-risking asia", "nearshoring asia",
        "asean investment", "asean economy", "asean gdp",
        "capital flows asia", "foreign investment asia",
        "fdi asean", "asia fdi",
        "supply chain relocation", "manufacturing shift asia",
        "southeast asia investment", "sea investment",
    ]
}

# Geographic required terms per theme — article MUST contain at least one
THEME_GEO_REQUIRED = {

    "Federal Reserve Policy": [
        "federal reserve", "fed ", "powell", "fomc", "fed funds",
        "wall street", "us economy", "u.s.", "american economy",
        "ecb", "lagarde", "bank of england", "governing council",
        "swiss national bank", "monetary policy",
        "central bank", "interest rate",
        "federal", "pmi", "manufacturing pmi", "flash pmi",
        "germany", "eurozone", "euro area",
    ],
    "Japan Yield Curve Control & BoJ Policy": [
        "japan", "japanese", "boj", "bank of japan",
        "yen", "jpy", "nikkei", "tokyo", "ueda", "jgb",
    ],
    "Southeast Asia Capital Flows": [
        "southeast asia", "asean", "singapore", "malaysia",
        "indonesia", "thailand", "vietnam", "philippines",
        "bank indonesia", "bsp", "bank negara",
        "monetary authority of singapore", "mas",
        "baht", "rupiah", "ringgit", "peso",
        "jakarta", "hanoi", "manila", "kuala lumpur", "bangkok",
        "india", "rbi", "rupee", "sensex", "nifty",
        "mas rate", "sgd", "dong",
        "asia ex-japan", "emerging asia",
        "inr", "reserve bank of india",
    ],
    "US Tariffs & Trade War": [
        "tariff", "tariffs", "trade war", "us trade",
        "trump trade", "import duty", "export control",
        "wto", "trade policy", "ustr", "decoupling",
        "de-risking", "chip ban", "section 301",
        "hormuz", "strait of hormuz", "oil blockade",
        "oil supply", "shipping disruption",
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
    "r/bitcoin": 4, "r/cryptocurrency": 3, "r/ethereum": 4,
    # Crypto news — institutional quality for blockchain theme
    "coindesk": 7, "cointelegraph": 6, "theblock": 7,
    "bitcoinmagazine": 6, "decrypt": 6, "cryptoslate": 5,
    # Tier 6 — unknown / unranked
    "_default": 5,
}

# Weighted bearish terms: (term, weight)
BEARISH_WEIGHTED = [
    # ── Market direction — strongest signals ──────────────────────────────────
    ("crashes", 0.5), ("crash", 0.4), ("market crash", 0.6), ("dow crashes", 0.6),
    ("selloff", 0.4), ("sell-off", 0.4), ("plunge", 0.45), ("plunges", 0.45),
    ("tumble", 0.35), ("tumbles", 0.35), ("slump", 0.3), ("slumps", 0.3),
    ("rout", 0.4), ("meltdown", 0.5), ("nosedive", 0.45), ("freefall", 0.5),
    ("tank", 0.4), ("tanks", 0.4), ("tanked", 0.4),
    # ── Market close language ────────────────────────────────────────────────
    ("ends down", 0.45), ("ends lower", 0.45), ("closes down", 0.45),
    ("closes lower", 0.45), ("falls lower", 0.4), ("opens lower", 0.35),
    ("down sharply", 0.4), ("lower on", 0.3), ("drops sharply", 0.4),
    # ── Rate & monetary policy — bearish context ─────────────────────────────
    ("hike", 0.25), ("rate hike", 0.4), ("tighten", 0.25), ("tightening", 0.3),
    ("hawkish", 0.35), ("higher for longer", 0.5), ("no rate cuts", 0.5),
    ("no cuts", 0.4), ("rate cuts before 2027", 0.5), ("no cuts before", 0.5),
    ("overheat", 0.3), ("inflationary", 0.3), ("above target", 0.3),
    ("sticky inflation", 0.4), ("inflation sticky", 0.4), ("inflation surge", 0.5),
    ("stagflation", 0.55), ("wage spiral", 0.4),
    ("rate on hold", 0.3), ("hold rates", 0.25), ("pause rate cuts", 0.35),
    # ── Economic weakness ────────────────────────────────────────────────────
    ("recession", 0.45), ("contraction", 0.4), ("slowdown", 0.3),
    ("stagnation", 0.4), ("stagflation", 0.55), ("downturn", 0.35),
    ("depression", 0.5), ("negative growth", 0.45), ("gdp shrinks", 0.5),
    ("gdp contracts", 0.5), ("below expectations", 0.35), ("misses forecast", 0.4),
    ("misses expectations", 0.4), ("disappoints", 0.3), ("weaker than expected", 0.4),
    # ── Crisis & stress language ─────────────────────────────────────────────
    ("crisis", 0.3), ("collapse", 0.45), ("default", 0.4), ("contagion", 0.45),
    ("debt crisis", 0.5), ("financial crisis", 0.55), ("banking crisis", 0.55),
    ("sovereign debt", 0.3), ("debt ceiling", 0.3), ("credit crunch", 0.5),
    ("liquidity crisis", 0.5), ("bank run", 0.55), ("insolvency", 0.5),
    ("downgrade", 0.35), ("junk status", 0.5), ("rating cut", 0.4),
    # ── Negative momentum ────────────────────────────────────────────────────
    ("fall", 0.2), ("falls", 0.2), ("fell", 0.2), ("fallen", 0.2),
    ("drop", 0.2), ("drops", 0.2), ("dropped", 0.2),
    ("decline", 0.2), ("declines", 0.2), ("declined", 0.2),
    ("slide", 0.2), ("slides", 0.2), ("sliding", 0.2),
    ("sink", 0.25), ("sinks", 0.25), ("sank", 0.25),
    ("dip", 0.15), ("dips", 0.15), ("retreat", 0.2), ("retreats", 0.2),
    ("weakens", 0.2), ("weakening", 0.2), ("deteriorates", 0.3),
    ("erodes", 0.25), ("eroding", 0.25), ("worsens", 0.3),
    # ── Risk & uncertainty language ──────────────────────────────────────────
    ("fear", 0.25), ("fears", 0.25), ("concern", 0.15), ("concerns", 0.15),
    ("warn", 0.2), ("warns", 0.2), ("warning", 0.2), ("warnings", 0.2),
    ("threat", 0.2), ("threatens", 0.25), ("threatening", 0.2),
    ("volatile", 0.2), ("volatility", 0.25), ("uncertainty", 0.2),
    ("uncertain", 0.2), ("instability", 0.3), ("unstable", 0.3),
    ("pressure", 0.15), ("stress", 0.2), ("strain", 0.2), ("squeeze", 0.25),
    ("risk", 0.1), ("risks", 0.1), ("risky", 0.15), ("risk-off", 0.35),
    ("downside risk", 0.4), ("tail risk", 0.4),
    # ── Geopolitical & conflict ──────────────────────────────────────────────
    ("war", 0.3), ("conflict", 0.25), ("sanction", 0.35), ("sanctions", 0.35),
    ("escalat", 0.3), ("escalation", 0.3), ("tension", 0.2), ("tensions", 0.2),
    ("looms", 0.3), ("roils", 0.35), ("rattles", 0.3), ("shocks", 0.3),
    ("disruption", 0.25), ("shortage", 0.3), ("supply disruption", 0.4),
    ("geopolitical", 0.2), ("crisis deepens", 0.45),
    # ── Inflation-specific bearish signals ───────────────────────────────────
    ("quickest jump", 0.4), ("fastest rise", 0.4), ("prices surge", 0.4),
    ("prices soar", 0.4), ("cost of living rises", 0.4),
    ("highest in", 0.35), ("multi-year high", 0.4), ("decades high", 0.4),
    ("40-year high", 0.5), ("30-year high", 0.45),
    # ── Tariff & trade pain ──────────────────────────────────────────────────
    ("tariff", 0.25), ("tariffs", 0.25), ("trade war", 0.4), ("trade dispute", 0.3),
    ("trade tensions", 0.3), ("protectionism", 0.3), ("import duty", 0.3),
    ("raised retail prices", 0.4), ("consumer squeezed", 0.4),
    # ── Currency weakness ────────────────────────────────────────────────────
    ("currency crisis", 0.5), ("devaluation", 0.4), ("depreciation", 0.3),
    ("capital flight", 0.45), ("capital outflow", 0.4), ("reserves depleted", 0.45),
    ("fx pressure", 0.35), ("currency pressure", 0.35),
    # ── China-specific bearish ───────────────────────────────────────────────
    ("china slowdown", 0.4), ("china deflation", 0.45), ("property slump", 0.45),
    ("youth unemployment", 0.4), ("overcapacity", 0.35), ("debt trap", 0.4),
    # ── Uncertainty phrases ──────────────────────────────────────────────────
    ("deep uncertainty", 0.4), ("doesn't know", 0.3), ("unclear path", 0.3),
    ("braces for", 0.3), ("faces headwinds", 0.35), ("headwinds", 0.25),
    ("weighs on", 0.3), ("drags on", 0.3), ("dampens", 0.25),
]
BEARISH_WORDS = [w for w, _ in BEARISH_WEIGHTED]  # backward compat

BULLISH_WEIGHTED = [
    # ── Rate & monetary easing — bullish context ──────────────────────────────
    ("rate cut", 0.45), ("rate cuts", 0.45), ("cut rates", 0.4),
    ("ease", 0.3), ("easing", 0.35), ("monetary easing", 0.45),
    ("dovish", 0.4), ("dovish pivot", 0.5), ("pivot", 0.35),
    ("pause", 0.25), ("rate pause", 0.3), ("hold steady", 0.2),
    ("relief", 0.3), ("stimulus", 0.35), ("support measures", 0.3),
    ("liquidity injection", 0.4), ("quantitative easing", 0.35),
    # ── Economic strength ────────────────────────────────────────────────────
    ("growth", 0.2), ("expansion", 0.3), ("recovery", 0.35), ("rebound", 0.35),
    ("resilient", 0.3), ("resilience", 0.3), ("strong", 0.2), ("robust", 0.25),
    ("solid", 0.2), ("healthy", 0.2), ("buoyant", 0.3), ("accelerat", 0.3),
    ("outperform", 0.35), ("exceeds", 0.3), ("surpasses", 0.3),
    ("beats forecast", 0.4), ("beats expectations", 0.45), ("beat expectations", 0.45),
    ("better than expected", 0.4), ("above expectations", 0.4),
    ("stronger than expected", 0.4), ("upside surprise", 0.45),
    # ── Market positive momentum ─────────────────────────────────────────────
    ("rally", 0.35), ("rallies", 0.35), ("rallied", 0.35),
    ("gain", 0.2), ("gains", 0.2), ("gained", 0.2),
    ("rise", 0.2), ("rises", 0.2), ("rose", 0.2), ("risen", 0.2),
    ("advance", 0.25), ("advances", 0.25), ("advanced", 0.25),
    ("surge", 0.3), ("surges", 0.3), ("surged", 0.3),
    ("soar", 0.3), ("soars", 0.3), ("soared", 0.3),
    ("climb", 0.25), ("climbs", 0.25), ("climbed", 0.25),
    ("jump", 0.25), ("jumps", 0.25), ("jumped", 0.25),
    ("bullish", 0.4), ("bull market", 0.45), ("upgrade", 0.35),
    ("risk-on", 0.4), ("optimism", 0.3), ("optimistic", 0.3),
    ("sentiment improves", 0.4), ("confidence rises", 0.4),
    # ── Trade & economic data positive ───────────────────────────────────────
    ("trade surplus", 0.35), ("record surplus", 0.45), ("record exports", 0.4),
    ("record high", 0.35), ("all-time high", 0.4), ("highest since", 0.3),
    ("strong exports", 0.35), ("export growth", 0.3),
    ("gdp growth", 0.35), ("gdp beats", 0.4), ("gdp expands", 0.35),
    ("jobs added", 0.35), ("unemployment falls", 0.4), ("low unemployment", 0.35),
    # ── Inflation cooling — bullish for markets ───────────────────────────────
    ("cooling", 0.35), ("cooled", 0.35), ("cools", 0.35),
    ("moderat", 0.3), ("moderating", 0.35), ("moderates", 0.35),
    ("easing inflation", 0.45), ("inflation falls", 0.45), ("inflation drops", 0.45),
    ("disinflation", 0.4), ("price stability", 0.3),
    ("below expectations", 0.1),  # inflation below = good
    # ── Stabilisation & positive signals ─────────────────────────────────────
    ("stabilise", 0.25), ("stabilize", 0.25), ("stabilising", 0.25),
    ("stabilizing", 0.25), ("stabilised", 0.25), ("stabilized", 0.25),
    ("improve", 0.2), ("improves", 0.2), ("improved", 0.2), ("improvement", 0.25),
    ("boost", 0.3), ("boosted", 0.3), ("lifted", 0.25), ("lifts", 0.25),
    ("support", 0.15), ("supported", 0.2), ("underpinned", 0.2),
    ("positive", 0.15), ("upbeat", 0.3), ("bright", 0.2),
    # ── Currency & EM positive signals ───────────────────────────────────────
    ("currency strengthens", 0.35), ("appreciates", 0.3), ("appreciation", 0.3),
    ("capital inflows", 0.4), ("foreign investment rises", 0.4),
    ("reserves rise", 0.35), ("fx reserves grow", 0.4),
    # ── China-specific bullish ───────────────────────────────────────────────
    ("china stimulus", 0.4), ("pboc eases", 0.45), ("china recovery", 0.4),
    ("china rebound", 0.4), ("exports beat", 0.4), ("trade surplus record", 0.45),
    ("china gdp beats", 0.45), ("china growth accelerates", 0.45),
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
    # Crypto news — institutional quality
    "coindesk.com", "cointelegraph.com", "theblock.co",
    "bitcoinmagazine.com", "decrypt.co", "cryptoslate.com",
    # Asia / regional press
    "asia.nikkei.com", "nikkei.com", "scmp.com",
    "straitstimes.com", "channelnewsasia.com",
    # EM / Global financial press
    "emerging-markets-real-estate.com",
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
    # Japan travel/culture noise
    "japan tourism", "japan travel", "visit japan", "cherry blossom",
    "japanese food", "anime", "manga", "sumo", "samurai",
    # SEA tourism noise
    "bali tourism", "thailand tourism", "vietnam travel",
    "singapore tourism", "malaysia food",
    # Crime / courts (unless financial crime)
    "murder", "shooting", "stabbing", "arrested for", "convicted of",
    "sentenced to", "pleaded guilty to", "assault",
    # Science / environment (unless macro-relevant)
    "climate change protest", "earthquake", "hurricane", "tornado", "wildfire",
    "asteroid", "space mission", "nasa", "species discovered",
    # Sports
    "world cup", "olympics", "championship", "tournament", "league title",
    "match result", "grand prix", "formula one race",
    # Crypto noise — pure tech without market relevance
    "blockchain gaming", "play to earn", "metaverse land",
    "nft art sale", "nft artwork", "celebrity nft", "nft collection drops",
    "crypto scam victim", "crypto romance scam", "pig butchering",
    "crypto hack personal", "wallet hacked individual",
]

# Require these minimum scores per theme to avoid weak matches
# Title match = 3pts, body match = 1pt — score of 3 means at least 1 title keyword hit
THEME_MIN_SCORES = {
    "Federal Reserve Policy":                 3,
    "US Inflation":                           3,
    "Blockchain & Digital Assets":            3,
    "US Tariffs & Trade War":                 1,
    "Japan Yield Curve Control & BoJ Policy": 1,
    "Southeast Asia Capital Flows":           1,
}

def classify_theme(title: str, content: str) -> str:
    title_lower = title.lower()
    text = (title + " " + (content or "")).lower()

    # Reject non-macro content
    # Short sport/entertainment terms need word-boundary check to avoid false positives:
    # "nfl" must NOT match inside "inflows", "nba" must NOT match inside "outbalance"
    for blocked in NON_MACRO_BLOCKLIST:
        if len(blocked) <= 5:
            padded = " " + title_lower + " "
            if (" " + blocked + " ") in padded:
                return "Other"
        else:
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

    # New themes exempt from title keyword requirement (long/niche keywords)
    EXEMPT_FROM_TITLE_CHECK = {
        "US Tariffs & Trade War",
        "Japan Yield Curve Control & BoJ Policy",
        "Southeast Asia Capital Flows",
        "Blockchain & Digital Assets",  # btc/eth are 3 chars, below len>=4 threshold
        "Federal Reserve Policy",        # ecb/fed are 3 chars, below len>=4 threshold
    }

    # Try themes in score order — if top theme fails geo/quality, try next
    sorted_themes = sorted(scores.items(), key=lambda x: x[1], reverse=True)

    for best, score in sorted_themes:
        min_score = THEME_MIN_SCORES.get(best, 2)
        if score < min_score:
            break  # all remaining themes score lower — give up

        # Title keyword check (skip for exempt themes)
        if best not in EXEMPT_FROM_TITLE_CHECK:
            title_keywords = [kw for kw in THEME_KEYWORDS[best] if kw in title_lower and len(kw) >= 4]
            content_keywords = [kw for kw in THEME_KEYWORDS[best] if kw in text and len(kw) >= 5]
            if not title_keywords and len(content_keywords) < 2:
                continue  # try next theme

        # Geographic constraint
        if best in THEME_GEO_REQUIRED:
            geo_terms = THEME_GEO_REQUIRED[best]
            if not any(g in text for g in geo_terms):
                continue  # try next theme

        # Theme-specific quality gates
        if best == "Japan Yield Curve Control & BoJ Policy":
            japan_macro_indicators = [
                "boj", "bank of japan", "yen", "jpy", "yield curve", "ycc",
                "rate", "hike", "policy", "inflation", "gdp", "economy",
                "carry trade", "jgb", "nikkei", "ueda", "monetary",
            ]
            if not any(ind in text for ind in japan_macro_indicators):
                continue  # try next theme

        elif best == "Southeast Asia Capital Flows":
            sea_macro_indicators = [
                "investment", "economy", "gdp", "growth", "manufacturing",
                "capital", "fdi", "supply chain", "trade", "export",
                "currency", "inflation", "central bank", "rate",
            ]
            if not any(ind in text for ind in sea_macro_indicators):
                continue  # try next theme

        elif best == "Blockchain & Digital Assets":
            # Very permissive — if it mentions crypto/bitcoin/blockchain, it's relevant
            blockchain_macro_indicators = [
                "price", "market", "rally", "crash", "sell", "buy", "trade",
                "regulation", "regulatory", "etf", "institutional", "adoption",
                "treasury", "reserve", "policy", "ban", "legal", "tax",
                "mining", "hash", "halving", "dominance", "volume",
                "exchange", "wallet", "defi", "stablecoin", "cbdc",
                "hedge", "risk", "volatility", "collateral", "valuation",
                "raises", "funding", "files", "launches", "acquires",
                "falls", "rises", "drops", "surges", "tumbles", "climbs",
                "below", "above", "hits", "rebounds", "plunges", "gains",
                "billion", "million", "record", "high", "low",
                "etf", "fund", "investment", "investor",
                "sec", "cftc", "lawsuit", "court", "ruling",
            ]
            if not any(ind in text for ind in blockchain_macro_indicators):
                continue  # try next theme

        return best  # passed all checks — this is the theme

    return "Other"  # no theme passed all checks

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
    geo_risk = ["crashes", "blitz", "lawfare", "missile", "aggression", "creeping"]
    score += sum(-0.3 for w in geo_risk if w in title_lower)

    # ── Explicit bearish market direction phrases ────────────────────────────
    bearish_phrases = [
        # Market close/direction
        "ends down", "ends lower", "falls lower", "closes lower", "closes down",
        "opens lower", "opens down", "trades lower", "down on the day",
        # Rate & policy bearish
        "no rate cuts", "rate cuts before 2027", "no cuts before",
        "no cuts until", "rates on hold", "hold rates steady",
        "higher for longer", "not cutting", "won't cut",
        "pause rate cuts", "delay rate cuts",
        # Market stress
        "sells off", "drops sharply", "plunges", "tumbles", "tanks",
        "deep uncertainty", "doesn't know what's going on",
        "braces for impact", "brace for",
        # Economic weakness
        "weaker than expected", "misses forecast", "misses expectations",
        "below consensus", "disappoints markets", "growth slows",
        "below target", "below estimate",
        # Inflation bad news
        "inflation reaccelerates", "inflation re-accelerates",
        "inflation picks up", "inflation rises again",
        "sticky prices", "price pressures persist",
    ]
    score += sum(-0.4 for p in bearish_phrases if p in text)

    # ── Explicit bullish market direction phrases ─────────────────────────────
    bullish_phrases = [
        # Market close/direction  
        "ends up", "ends higher", "closes higher", "closes up",
        "opens higher", "trades higher", "up on the day",
        "extends gains", "adds to gains",
        # Rate & policy bullish
        "cuts rates", "rate cut confirmed", "dovish surprise",
        "faster than expected cuts", "earlier than expected cuts",
        "inflation cooling faster", "disinflation accelerates",
        # Economic good news
        "beats forecast", "beats expectations", "exceeds expectations",
        "above consensus", "above estimate", "upside surprise",
        "better than feared", "stronger than expected",
        # Jobs good news
        "jobs beat", "employment rises", "unemployment falls",
        "hiring accelerates", "wages rise moderately",
    ]
    score += sum(0.4 for p in bullish_phrases if p in text)

    # ── Hard overrides — title direction forces minimum score ─────────────────
    # If headline clearly says market went down — cannot be Bullish
    if any(p in title_lower for p in ["ends down", "ends lower", "closes down",
                                       "falls sharply", "drops sharply", "plunges",
                                       "no rate cuts", "tanks", "crashes"]):
        score = min(score, -0.25)  # force at least Bearish

    # If headline clearly says market went up — cannot be Bearish
    if any(p in title_lower for p in ["ends up", "ends higher", "closes higher",
                                       "rallies", "surges", "soars", "beats expectations"]):
        score = max(score, 0.25)  # force at least Bullish

    # Inflation spike phrases — bearish regardless of other signals
    inflation_spike = ["quickest jump", "fastest rise", "prices surge", "prices soar",
                       "highest in", "multi-year high", "decades high",
                       "40-year high", "30-year high", "hottest since"]
    score += sum(-0.4 for w in inflation_spike if w in text)

    # ── Negation handling — "not", "no", "don't" before bullish words ─────────
    # Simple check: if "no" or "not" precedes a bullish term, reverse signal
    negation_patterns = [
        ("no growth", -0.3), ("not growing", -0.3), ("no recovery", -0.4),
        ("no rebound", -0.4), ("no rally", -0.3), ("not recovering", -0.35),
        ("no improvement", -0.3), ("no progress", -0.25),
        ("fails to rally", -0.4), ("fails to recover", -0.4),
        ("unable to recover", -0.4), ("struggles to grow", -0.35),
    ]
    score += sum(w for p, w in negation_patterns if p in text)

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

# ── Batch ingestion helpers ───────────────────────────────────────────────────
_DEBUG_PREPARE = False   # set False after debugging is done

def prepare_article(db: Session, title: str, content: str, source: str,
                    url: str, published_at, source_type: str = "news") -> dict | None:
    if not title or title == "[Removed]" or len(title) < 10:
        return None

    # Source quality gate
    if source_type not in ("central_bank", "regulatory"):
        if not is_allowed_source(url or "", source or ""):
            if _DEBUG_PREPARE:
                print(f"[DEBUG] SOURCE BLOCKED: '{title[:60]}' | url={url[:40] if url else 'none'}")
            return None

    theme_name = classify_theme(title, content or "")
    if theme_name == "Other":
        if _DEBUG_PREPARE:
            print(f"[DEBUG] THEME=Other: '{title[:70]}'")
        return None

    # Hard dedup on URL
    if url and db.query(Article).filter(Article.url == url).first():
        return None

    # Exact title dedup
    if db.query(Article).filter(Article.title == title).first():
        return None

    # Fuzzy title dedup
    norm = normalise_title(title)
    recent_titles = db.query(Article.title).order_by(Article.id.desc()).limit(500).all()
    for (existing_title,) in recent_titles:
        sim = levenshtein_similarity(norm, normalise_title(existing_title))
        if sim > 0.75:
            return None

    return {
        "title":        title,
        "content":      content,
        "source":       source,
        "url":          url,
        "published_at": published_at,
        "source_type":  source_type,
        "theme":        theme_name,
    }


async def bulk_save_articles(db: Session, candidates: list[dict]) -> int:
    """
    Batch-scores all candidates with ONE HuggingFace API call (chunked),
    then bulk-inserts. Much faster than one FinBERT call per article.
    """
    if not candidates:
        return 0

    from app.sentiment_engine import finbert_batch_score
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from app.models import Theme as ThemeModel

    titles = [c["title"] for c in candidates]
    scores = await finbert_batch_score(titles)  # 1-5 API calls for all articles

    saved = 0
    for candidate, (sentiment, method) in zip(candidates, scores):
        source_type = candidate["source_type"]
        theme_name  = candidate["theme"]

        db.add(Article(
            title        = candidate["title"],
            content      = candidate["content"],
            source       = f"[{source_type.upper()}] {candidate['source']}",
            url          = candidate["url"],
            published_at = candidate["published_at"],
            theme        = theme_name,
            sentiment    = sentiment,
            source_tier  = get_source_tier(candidate["source"]),
        ))

        stmt = pg_insert(ThemeModel.__table__).values(
            name=theme_name, article_count=1, trend_score=0, status="neutral"
        ).on_conflict_do_update(
            index_elements=["name"],
            set_={"article_count": ThemeModel.__table__.c.article_count + 1}
        )
        db.execute(stmt)
        saved += 1

    db.commit()
    print(f"[Ingest] Bulk saved {saved} articles")
    return saved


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
async def fetch_raw_newsapi(days_back: int = 1) -> list[dict]:
    """Fetch raw articles from NewsAPI without saving — returns candidate dicts."""
    from datetime import timedelta
    api_key = os.getenv("NEWS_API_KEY")
    if not api_key:
        return []
    from_date = (datetime.now(timezone.utc) - timedelta(days=days_back)).strftime("%Y-%m-%d")
    raw = []
    async with httpx.AsyncClient() as client:
        for query in MACRO_QUERIES:
            try:
                r = await client.get(
                    "https://newsapi.org/v2/everything",
                    params={"q": query, "apiKey": api_key, "language": "en",
                            "sortBy": "publishedAt", "pageSize": 10,
                            "from": from_date},
                    timeout=10,
                )
                if r.status_code == 200:
                    for a in r.json().get("articles", []):
                        raw.append({
                            "title": a.get("title", ""),
                            "content": a.get("description", ""),
                            "source": a.get("source", {}).get("name", "NewsAPI"),
                            "url": a.get("url", ""),
                            "published_at": a.get("publishedAt"),
                            "source_type": "news",
                        })
            except Exception:
                continue
    return raw


async def fetch_raw_rss_feeds() -> list[dict]:
    """Fetch raw articles from all RSS feeds including crypto."""
    raw = []
    async def _fetch(client, name, url, source_type="news"):
        try:
            r = await client.get(url, timeout=10)
            if r.status_code != 200:
                return
            root = ET.fromstring(r.text)
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            items = root.findall(".//item") or root.findall(".//atom:entry", ns)
            for item in items[:20]:
                title = (getattr(item.find("title"), "text", "") or
                         getattr(item.find("atom:title", ns), "text", "") or "").strip()
                link  = (getattr(item.find("link"), "text", "") or
                         (item.find("atom:link", ns) or {}).get("href", "") or "").strip()
                desc  = (getattr(item.find("description"), "text", "") or
                         getattr(item.find("atom:summary", ns), "text", "") or "").strip()
                pub   = (getattr(item.find("pubDate"), "text", "") or
                         getattr(item.find("atom:updated", ns), "text", "") or
                         datetime.now(timezone.utc))
                if title:
                    raw.append({"title": title, "content": desc, "source": name,
                                "url": link, "published_at": pub, "source_type": source_type})
        except Exception:
            pass

    async with httpx.AsyncClient(follow_redirects=True) as client:
        tasks = (
            [_fetch(client, n, u) for n, u in RSS_FEEDS] +
            [_fetch(client, n, u, "central_bank") for n, u in CENTRAL_BANK_FEEDS] +
            [_fetch(client, n, u, "regulatory") for n, u in REGULATORY_FEEDS] +
            [_fetch(client, n, u, "news") for n, u in CRYPTO_RSS_FEEDS] +
            [_fetch(client, n, u, "news") for n, u in REGIONAL_RSS_FEEDS]
        )
        await asyncio.gather(*tasks)
    return raw


async def fetch_raw_reddit() -> list[dict]:
    """Fetch raw Reddit posts."""
    raw = []
    headers = {"User-Agent": "MacroSight/1.0 (macro economics research tool)"}
    async def _fetch(client, name, url):
        try:
            r = await client.get(url, timeout=10)
            if r.status_code != 200:
                return
            for post in r.json().get("data", {}).get("children", []):
                d = post.get("data", {})
                title = d.get("title", "")
                score = d.get("score", 0)
                if score < 10 or not title:
                    continue
                link = f"https://reddit.com{d.get('permalink', '')}"
                selftext = (d.get("selftext", "") or "")[:200]
                pub = datetime.fromtimestamp(d.get("created_utc", 0), tz=timezone.utc)
                raw.append({"title": title,
                            "content": f"[Reddit {name} | {score} upvotes] {selftext}",
                            "source": name, "url": link,
                            "published_at": pub, "source_type": "community"})
        except Exception:
            pass
    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        await asyncio.gather(*[_fetch(client, n, u) for n, u in REDDIT_SUBS])
    return raw


async def fetch_raw_youtube() -> list[dict]:
    """Fetch raw YouTube video titles."""
    api_key = os.getenv("YOUTUBE_API_KEY")
    if not api_key:
        return []
    raw = []
    async with httpx.AsyncClient() as client:
        for channel_name, channel_id in YOUTUBE_CHANNELS:
            try:
                r = await client.get(
                    "https://www.googleapis.com/youtube/v3/search",
                    params={"key": api_key, "channelId": channel_id,
                            "part": "snippet", "order": "date",
                            "maxResults": 10, "type": "video"},
                    timeout=10,
                )
                if r.status_code != 200:
                    continue
                for item in r.json().get("items", []):
                    snippet = item.get("snippet", {})
                    title = snippet.get("title", "")
                    desc  = snippet.get("description", "")[:300]
                    vid_id = item.get("id", {}).get("videoId", "")
                    url    = f"https://youtube.com/watch?v={vid_id}"
                    pub    = snippet.get("publishedAt", datetime.now(timezone.utc))
                    if title:
                        raw.append({"title": f"[VIDEO] {title}", "content": desc,
                                    "source": channel_name, "url": url,
                                    "published_at": pub, "source_type": "video"})
            except Exception:
                continue
    return raw


async def fetch_raw_gnews() -> list[dict]:
    """Fetch raw GNews articles."""
    api_key = os.getenv("GNEWS_API_KEY")
    if not api_key:
        return []
    raw = []
    async with httpx.AsyncClient() as client:
        for query in ["inflation economy", "central bank rates", "emerging markets", "china economy", "bitcoin crypto"]:
            try:
                r = await client.get("https://gnews.io/api/v4/search",
                    params={"q": query, "token": api_key, "lang": "en", "max": 10}, timeout=10)
                if r.status_code == 200:
                    for a in r.json().get("articles", []):
                        raw.append({
                            "title": a.get("title", ""),
                            "content": a.get("description", ""),
                            "source": a.get("source", {}).get("name", "GNews"),
                            "url": a.get("url", ""),
                            "published_at": a.get("publishedAt"),
                            "source_type": "news",
                        })
            except Exception:
                continue
    return raw


async def fetch_and_store_news(db: Session, days_back: int = 1):
    """
    Refactored batch pipeline:
    Step 1 — Fetch raw articles from all 7 sources in parallel (no FinBERT yet)
    Step 2 — Filter/dedup candidates (fast, no API calls)
    Step 3 — Batch score all candidates with FinBERT (1-5 API calls total)
    Step 4 — Bulk insert to database
    Step 5 — Recalculate Bollinger Band trends

    Before: 270 articles × 1 API call each = 270 API calls
    After:  270 articles ÷ 64 per chunk   = 5 API calls  (~10x faster)
    """
    print("[Ingest] Step 1: Fetching from all sources in parallel...")
    raw_results = await asyncio.gather(
        fetch_raw_newsapi(days_back=days_back),
        fetch_raw_rss_feeds(),
        fetch_raw_reddit(),
        fetch_raw_youtube(),
        fetch_raw_gnews(),
    )

    all_raw = []
    for result in raw_results:
        all_raw.extend(result)
    print(f"[Ingest] Step 1 complete: {len(all_raw)} raw articles fetched")

    print("[Ingest] Step 2: Filtering and deduplicating candidates...")
    candidates = []
    seen_titles = set()
    for a in all_raw:
        title = a.get("title", "")
        if not title or title in seen_titles:
            continue
        seen_titles.add(title)
        candidate = prepare_article(
            db,
            title,
            a.get("content", ""),
            a.get("source", ""),
            a.get("url", ""),
            a.get("published_at"),
            a.get("source_type", "news"),
        )
        if candidate:
            candidates.append(candidate)

    print(f"[Ingest] Step 2 complete: {len(candidates)} candidates passed filters")

    print(f"[Ingest] Step 3+4: Batch scoring {len(candidates)} articles with FinBERT...")
    saved = await bulk_save_articles(db, candidates)
    print(f"[Ingest] Step 3+4 complete: {saved} articles saved")

    print("[Ingest] Step 5: Recalculating Bollinger Band trends...")
    from app.trend_engine import recalculate_all_themes
    recalculate_all_themes(db)
    print("[Ingest] Complete.")
    return {"saved": saved, "candidates": len(candidates), "raw_fetched": len(all_raw)}

async def _ingest_with_own_session(days_back: int):
    """Background tasks outlive the request — the request-scoped session from
    Depends(get_db) may already be closed by the time this runs. Own session."""
    db = SessionLocal()
    try:
        await fetch_and_store_news(db, days_back=days_back)
    finally:
        db.close()


@router.post("/ingest", dependencies=[Depends(require_admin_key)])
async def ingest_news(background_tasks: BackgroundTasks, days_back: int = 1):
    """
    Multi-source ingestion across 7 source types.

    ?days_back=N  backfill up to N days of history via NewsAPI (max 30).
    Use to fill timeline gaps: POST /api/news/ingest?days_back=20
    Protected: requires X-Admin-Key when ADMIN_API_KEY is set.
    """
    background_tasks.add_task(_ingest_with_own_session, min(days_back, 30))
    return {
        "message": f"Ingestion started (days_back={days_back}). Tip: use ?days_back=20 to backfill gaps.",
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

# ── Targeted backfill queries for underserved themes ─────────────────────────
BACKFILL_QUERIES = {
    "US Tariffs & Trade War": [
        "tariffs trade war 2026",
        "Trump tariffs China trade",
        "export controls semiconductor",
        "trade war supply chain",
        "protectionism decoupling trade",
        "US China tariff retaliation",
        "USTR section 301 tariffs",
        "trade deficit tariffs economy",
        "chip ban export restrictions",
        "tariffs inflation consumers",
    ],
    "Japan Yield Curve Control & BoJ Policy": [
        "Bank of Japan Ueda rate hike",
        "yen carry trade unwind",
        "JGB yield curve control BOJ",
        "yen dollar exchange rate BOJ",
        "Japan monetary policy normalisation",
        "BOJ rate decision yen",
        "Japanese yen intervention FX",
        "Japan inflation wages BOJ",
        "yen weakens strengthens dollar",
        "carry trade unwinding global",
    ],
    "Southeast Asia Capital Flows": [
        "ASEAN foreign direct investment",
        "Vietnam manufacturing FDI economy",
        "Indonesia economy investment growth",
        "China plus one Southeast Asia",
        "emerging Asia capital flows",
        "Southeast Asia supply chain",
        "India manufacturing investment economy",
        "Singapore Malaysia Thailand economy",
        "ASEAN central bank monetary policy",
        "Asia capital outflows foreign investors",
    ],
}

@router.post("/backfill", dependencies=[Depends(require_admin_key)])
async def backfill_themes(
    background_tasks: BackgroundTasks,
    days: int = 30,
):
    """
    Backfill articles for the 3 new themes from the past N days.
    Uses targeted queries specifically designed for each theme.
    NewsAPI free tier supports up to 30 days of historical data.
    Call this once after adding new themes to populate their history.
    Protected: requires X-Admin-Key when ADMIN_API_KEY is set.
    """
    async def _run_backfill(days: int):
        api_key = os.getenv("NEWS_API_KEY")
        if not api_key:
            print("[Backfill] No NEWS_API_KEY — skipping NewsAPI backfill")
            return
        # Own session — the request-scoped one is closed once the response returns
        db = SessionLocal()
        try:
            from datetime import timedelta
            print(f"[Backfill] Starting {days}-day backfill for 3 underserved themes...")
            total_saved = 0

            # Fetch day by day to maximise article variety
            # NewsAPI returns different results when you narrow the date range
            for days_ago in range(days, 0, -3):  # step 3 days at a time
                from_dt = datetime.now(timezone.utc) - timedelta(days=days_ago)
                to_dt   = from_dt + timedelta(days=3)
                from_str = from_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                to_str   = to_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

                raw = []
                async with httpx.AsyncClient() as client:
                    for theme_name, queries in BACKFILL_QUERIES.items():
                        for query in queries:
                            try:
                                r = await client.get(
                                    "https://newsapi.org/v2/everything",
                                    params={
                                        "q": query,
                                        "apiKey": api_key,
                                        "language": "en",
                                        "sortBy": "publishedAt",
                                        "pageSize": 10,
                                        "from": from_str,
                                        "to": to_str,
                                    },
                                    timeout=15,
                                )
                                if r.status_code == 200:
                                    for a in r.json().get("articles", []):
                                        raw.append({
                                            "title":        a.get("title", ""),
                                            "content":      a.get("description", ""),
                                            "source":       a.get("source", {}).get("name", "NewsAPI"),
                                            "url":          a.get("url", ""),
                                            "published_at": a.get("publishedAt"),
                                            "source_type":  "news",
                                        })
                                await asyncio.sleep(0.1)  # rate limit courtesy
                            except Exception:
                                continue

                # Filter and save this batch
                candidates = []
                seen = set()
                for a in raw:
                    title = a.get("title", "")
                    if not title or title in seen:
                        continue
                    seen.add(title)
                    candidate = prepare_article(
                        db, title, a.get("content",""),
                        a.get("source",""), a.get("url",""),
                        a.get("published_at"), "news"
                    )
                    if candidate:
                        candidates.append(candidate)

                if candidates:
                    saved = await bulk_save_articles(db, candidates)
                    total_saved += saved
                    print(f"[Backfill] {from_str[:10]} to {to_str[:10]}: saved {saved} articles")

            # Recalculate Bollinger Bands with new historical data
            from app.trend_engine import recalculate_all_themes
            recalculate_all_themes(db)
            print(f"[Backfill] Complete — {total_saved} total articles saved across 3 themes")
        finally:
            db.close()

    background_tasks.add_task(_run_backfill, days)
    return {
        "message": f"Backfill started for {days} days of history",
        "themes": list(BACKFILL_QUERIES.keys()),
        "note": "This runs in the background — check logs for progress. Takes 2-5 minutes."
    }


@router.post("/recalculate")
def recalculate_trends(db: Session = Depends(get_db)):
    from app.trend_engine import recalculate_all_themes
    results = recalculate_all_themes(db)
    return {"recalculated": len(results), "themes": results}

@router.delete("/theme/{theme_name}", dependencies=[Depends(require_admin_key)])
def delete_theme(theme_name: str, db: Session = Depends(get_db)):
    """Delete a theme and all its articles from the database.
    Protected: requires X-Admin-Key when ADMIN_API_KEY is set."""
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

@router.post("/rescore", dependencies=[Depends(require_admin_key)])
def rescore_all_articles(db: Session = Depends(get_db)):
    """Re-score AND re-classify all existing articles with latest keyword/sentiment lists.
    Call after updating THEME_KEYWORDS, BEARISH_WORDS, or BULLISH_WORDS.
    Protected: requires X-Admin-Key when ADMIN_API_KEY is set."""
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
