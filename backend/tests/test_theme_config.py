"""
Tests for app/theme_config.py — the single source of truth for theme definitions.

Guards the consolidation: if someone reintroduces a duplicate theme dict in
news.py, risks.py or the frontend, these tests are the tripwire.
"""
import pytest

from app.theme_config import (
    THEMES,
    THEME_KEYWORDS,
    THEME_MIN_SCORES,
    THEME_GEO_REQUIRED,
    THEME_MACRO_INDICATORS,
    EXEMPT_FROM_TITLE_CHECK,
    BACKFILL_QUERIES,
    STATIC_RISKS,
    THEME_NAMES,
    MACRO_QUERIES,
    public_config,
)


class TestThemeStructure:
    def test_every_theme_has_keywords(self):
        for name, cfg in THEMES.items():
            assert cfg.get("keywords"), f"{name} has no keywords"
            assert all(isinstance(k, str) and k for k in cfg["keywords"])

    def test_keywords_are_lowercase(self):
        """classify_theme() lowercases the article text, so uppercase keywords
        would silently never match."""
        for name, cfg in THEMES.items():
            bad = [k for k in cfg["keywords"] if k != k.lower()]
            assert not bad, f"{name} has non-lowercase keywords: {bad[:5]}"

    def test_min_scores_are_sane(self):
        for name, score in THEME_MIN_SCORES.items():
            assert 1 <= score <= 10, f"{name} min_score={score} out of range"

    def test_every_theme_has_a_label(self):
        for name, cfg in THEMES.items():
            assert cfg.get("label"), f"{name} has no display label"

    def test_no_duplicate_keywords_within_a_theme(self):
        for name, cfg in THEMES.items():
            kws = cfg["keywords"]
            dupes = {k for k in kws if kws.count(k) > 1}
            assert not dupes, f"{name} repeats keywords: {sorted(dupes)[:5]}"


class TestDerivedViews:
    """The derived dicts must stay consistent with THEMES — they are what the
    rest of the app imports."""

    def test_keywords_view_matches_source(self):
        assert set(THEME_KEYWORDS) == set(THEMES)
        for name in THEMES:
            assert THEME_KEYWORDS[name] is THEMES[name]["keywords"]

    def test_min_scores_view_covers_all_themes(self):
        assert set(THEME_MIN_SCORES) == set(THEMES)

    def test_optional_views_are_subsets(self):
        for view in (THEME_GEO_REQUIRED, THEME_MACRO_INDICATORS,
                     BACKFILL_QUERIES, STATIC_RISKS):
            assert set(view).issubset(set(THEMES))

    def test_exempt_set_is_subset(self):
        assert EXEMPT_FROM_TITLE_CHECK.issubset(set(THEMES))

    def test_theme_names_ordering(self):
        assert THEME_NAMES == list(THEMES)

    def test_macro_queries_present(self):
        assert len(MACRO_QUERIES) > 0
        assert all(isinstance(q, str) and q for q in MACRO_QUERIES)


class TestStaticRisks:
    def test_shape(self):
        valid_classes = {"equities", "fx", "rates", "credit", "general"}
        valid_sev = {"high", "medium", "low"}
        for name, risks in STATIC_RISKS.items():
            assert risks, f"{name} has an empty static_risks list"
            for r in risks:
                assert r["implication"].strip()
                assert r["asset_class"] in valid_classes, f"{name}: {r['asset_class']}"
                assert r["severity"] in valid_sev, f"{name}: {r['severity']}"


class TestPublicConfig:
    """What the frontend consumes via GET /api/themes/config."""

    def test_shape(self):
        cfg = public_config()
        assert len(cfg) == len(THEMES)
        for entry in cfg:
            assert set(entry) == {"name", "label", "keywords"}
            assert entry["name"] in THEMES
            assert entry["keywords"], "keywords must not be empty"

    def test_keyword_list_is_trimmed(self):
        """The UI only needs a handful for suggestions — don't ship 500."""
        for entry in public_config():
            assert len(entry["keywords"]) <= 12


class TestNoDuplicateDefinitions:
    """Tripwire: these dicts must NOT be redefined in the routers."""

    @pytest.mark.parametrize("module_path,symbol", [
        ("app/routers/news.py", "THEME_KEYWORDS = {"),
        ("app/routers/news.py", "THEME_GEO_REQUIRED = {"),
        ("app/routers/news.py", "THEME_MIN_SCORES = {"),
        ("app/routers/news.py", "BACKFILL_QUERIES = {"),
        ("app/routers/risks.py", "STATIC_RISKS = {"),
    ])
    def test_not_redefined_in_router(self, module_path, symbol):
        import io, os
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = io.open(os.path.join(root, module_path), encoding="utf-8").read()
        assert symbol not in src, (
            f"{module_path} redefines {symbol.split(' =')[0]} — it must be "
            f"imported from app.theme_config instead"
        )


class TestClassifierIntegration:
    """End-to-end: the classifier reads from theme_config and still works."""

    @pytest.mark.parametrize("title,content,expected", [
        ("Fed holds rates steady as Powell signals higher for longer",
         "FOMC decision", "Federal Reserve Policy"),
        ("US CPI inflation rises 0.3% as consumer prices climb",
         "core inflation data", "US Inflation"),
        ("Trump announces new tariffs on Chinese imports",
         "trade war escalation US", "US Tariffs & Trade War"),
        ("Bank of Japan raises rates as yen carry trade unwinds",
         "BOJ Ueda policy", "Japan Yield Curve Control & BoJ Policy"),
        ("Vietnam FDI surges as manufacturing shifts from China",
         "ASEAN investment economy", "Southeast Asia Capital Flows"),
        ("Bitcoin ETF inflows hit record as institutional adoption grows",
         "crypto market rally", "Blockchain & Digital Assets"),
        ("Lakers beat Celtics in overtime thriller", "NBA game", "Other"),
        ("New cancer drug shows promise in clinical trial", "FDA biotech", "Other"),
    ])
    def test_classify(self, title, content, expected):
        from app.routers.news import classify_theme
        assert classify_theme(title, content) == expected
