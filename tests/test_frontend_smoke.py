"""Unit tests for scripts/frontend_smoke.py pure helpers.

Covers frontend detection, Streamlit page discovery, HTML-leak /
traceback pattern matching, and benign-404 filtering. The live
playwright end-to-end behavior is exercised in manual smoke runs rather
than here, since spinning up a real browser per test would be slow and
fragile.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_SCRIPT_PATH = (
    Path(__file__).resolve().parents[1] / "scripts" / "frontend_smoke.py"
)


@pytest.fixture(scope="module")
def smoke():
    """Load scripts/frontend_smoke.py as a module without executing main."""
    spec = importlib.util.spec_from_file_location("frontend_smoke", _SCRIPT_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["frontend_smoke"] = module
    spec.loader.exec_module(module)
    return module


# ──────────── detect_frontend ─────────────────────────────────────────────


def test_detect_frontend_none(smoke, tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# no frontend")
    spec = smoke.detect_frontend(tmp_path)
    assert spec.framework == "none"
    assert spec.entry is None
    assert spec.pages == []


def test_detect_frontend_streamlit_root_app(smoke, tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("import streamlit as st\nst.title('hi')\n")
    spec = smoke.detect_frontend(tmp_path)
    assert spec.framework == "streamlit"
    assert spec.entry == tmp_path / "app.py"
    assert spec.pages == ["/"]
    assert spec.env == {"PYTHONPATH": str(tmp_path)}


def test_detect_frontend_streamlit_nested_entry(smoke, tmp_path: Path) -> None:
    (tmp_path / "src" / "ui").mkdir(parents=True)
    (tmp_path / "src" / "ui" / "app.py").write_text(
        "from streamlit import title\ntitle('hi')\n"
    )
    spec = smoke.detect_frontend(tmp_path)
    assert spec.framework == "streamlit"
    assert spec.entry == tmp_path / "src" / "ui" / "app.py"


def test_detect_frontend_streamlit_ignores_pages_subdir(
    smoke, tmp_path: Path
) -> None:
    """A file under pages/ should never be picked as the entry."""
    (tmp_path / "src" / "ui" / "pages").mkdir(parents=True)
    (tmp_path / "src" / "ui" / "pages" / "1_Foo.py").write_text(
        "import streamlit as st\n"
    )
    (tmp_path / "src" / "ui" / "app.py").write_text("import streamlit as st\n")
    spec = smoke.detect_frontend(tmp_path)
    assert spec.entry and spec.entry.name == "app.py"
    assert "pages" not in spec.entry.parts


def test_detect_frontend_node(smoke, tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        '{"name": "x", "scripts": {"dev": "vite"}}'
    )
    spec = smoke.detect_frontend(tmp_path)
    assert spec.framework == "node"
    assert spec.pages == ["/"]


def test_detect_frontend_node_without_start_script(
    smoke, tmp_path: Path
) -> None:
    """A package.json without dev/start scripts should not count as node."""
    (tmp_path / "package.json").write_text(
        '{"name": "x", "scripts": {"test": "jest"}}'
    )
    spec = smoke.detect_frontend(tmp_path)
    assert spec.framework == "none"


def test_streamlit_preferred_over_node_when_both_present(
    smoke, tmp_path: Path
) -> None:
    (tmp_path / "app.py").write_text("import streamlit as st\n")
    (tmp_path / "package.json").write_text(
        '{"scripts": {"dev": "next dev"}}'
    )
    spec = smoke.detect_frontend(tmp_path)
    assert spec.framework == "streamlit"


# ──────────── discover_streamlit_pages ────────────────────────────────────


def test_discover_pages_no_pages_dir(smoke, tmp_path: Path) -> None:
    entry = tmp_path / "app.py"
    entry.write_text("import streamlit as st\n")
    assert smoke.discover_streamlit_pages(entry) == ["/"]


def test_discover_pages_strips_digit_prefix(smoke, tmp_path: Path) -> None:
    entry = tmp_path / "app.py"
    entry.write_text("import streamlit as st\n")
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()
    (pages_dir / "1_Run_Evaluation.py").write_text("")
    (pages_dir / "2_Results.py").write_text("")
    (pages_dir / "10_Documentation.py").write_text("")
    pages = smoke.discover_streamlit_pages(entry)
    assert pages[0] == "/"
    assert "/Run_Evaluation" in pages
    assert "/Results" in pages
    assert "/Documentation" in pages


def test_discover_pages_skips_underscore_prefix(smoke, tmp_path: Path) -> None:
    entry = tmp_path / "app.py"
    entry.write_text("import streamlit as st\n")
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()
    (pages_dir / "_private.py").write_text("")
    (pages_dir / "1_Public.py").write_text("")
    pages = smoke.discover_streamlit_pages(entry)
    assert "/Public" in pages
    assert not any("private" in p for p in pages)


# ──────────── PageResult / pattern matching ────────────────────────────────


def test_page_result_passed_requires_http_200_and_clean(smoke) -> None:
    r = smoke.PageResult(path="/", url="http://x/", http_status=200)
    assert r.passed is True


def test_page_result_failed_on_404(smoke) -> None:
    r = smoke.PageResult(path="/", url="http://x/", http_status=404)
    assert r.passed is False


def test_page_result_failed_on_any_signal(smoke) -> None:
    base = {"path": "/", "url": "http://x/", "http_status": 200}
    assert not smoke.PageResult(**base, traceback_snippets=["x"]).passed
    assert not smoke.PageResult(**base, html_leaks=["<span class='x'>"]).passed
    assert not smoke.PageResult(**base, console_errors=["oops"]).passed
    assert not smoke.PageResult(
        **base, failed_requests=[{"url": "x", "status": 500}]
    ).passed


def test_html_leak_pattern_catches_tier_badge(smoke) -> None:
    text = 'some label <span class="tier-badge" style="...">B</span> rest'
    matches = [
        p.search(text) for p in smoke._HTML_LEAK_PATTERNS
    ]
    assert any(m is not None for m in matches)


def test_html_leak_pattern_ignores_plain_lt(smoke) -> None:
    """Plain `<` (e.g. `x < 5`) should not trigger the leak detector."""
    text = "result: x < 5 and y > 3"
    assert not any(p.search(text) for p in smoke._HTML_LEAK_PATTERNS)


def test_html_leak_pattern_ignores_bare_tags_without_attrs(smoke) -> None:
    """We only flag attribute-bearing tags to avoid false positives."""
    text = "<br> <hr> <p>"
    assert not any(p.search(text) for p in smoke._HTML_LEAK_PATTERNS)


def test_traceback_markers_cover_common_errors(smoke) -> None:
    errors = [
        "Traceback (most recent call last):",
        "ModuleNotFoundError: No module named 'src'",
        "KeyError: 'missing'",
        "AttributeError: 'NoneType' object has no attribute 'x'",
    ]
    for e in errors:
        assert any(m in e for m in smoke._TRACEBACK_MARKERS), f"missed: {e}"


# ──────────── benign 404 filter ────────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8501/Results/_stcore/health",
        "http://localhost:8501/_stcore/host-config",
        "http://localhost:8501/favicon.ico",
    ],
)
def test_benign_404_filter_skips_known_noise(smoke, url: str) -> None:
    assert smoke._is_benign_404(url) is True


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8501/api/data",
        "http://localhost:8501/some/other/resource",
        "http://localhost:8501/missing.json",
    ],
)
def test_benign_404_filter_rejects_real_failures(smoke, url: str) -> None:
    assert smoke._is_benign_404(url) is False


# ──────────── find_free_port ───────────────────────────────────────────────


def test_find_free_port_returns_usable_port(smoke) -> None:
    port = smoke.find_free_port(start=9000, end=9100)
    assert 9000 <= port < 9100


def test_find_free_port_raises_when_range_empty(smoke) -> None:
    with pytest.raises(RuntimeError):
        smoke.find_free_port(start=9000, end=9000)
