#!/usr/bin/env python3
"""ClawHarness frontend smoke test runner.

Used by the L2-e2e `page-accessible` rule and by the evaluator SKILL to
actually start a frontend service, visit every discoverable page with a
headless browser, and fail verification if any page shows:

- A Python traceback rendered in the DOM (Streamlit surfaces exceptions
  inside a red error box — playwright can see the text)
- Raw HTML leakage as text (e.g. `<span class="...">` appearing literally
  because `unsafe_allow_html=True` was missed or `st.expander(label=...)`
  was used with an HTML string)
- Browser console errors
- Failed network requests (4xx/5xx, excluding Streamlit's benign
  `/_stcore/health` and `/_stcore/host-config` 404s on sub-pages)

Two modes:

1. **Rule mode** (default): start service → check every page → kill service
   → print ``SMOKE_PASS`` / ``SMOKE_FAIL: <reason>`` on the last stdout line
   so the rule's ``pass_pattern`` can match. Exit 0 on PASS, 1 on FAIL,
   2 on setup error (no frontend / service won't start).

2. **Persistent mode**: if ``--pid-file`` or env ``HARNESS_SERVICE_PID_FILE``
   is set, on PASS the script writes ``"<pid> <port>"`` to the file and
   leaves the service running so the human reviewer can access the URL.
   On FAIL the service is always killed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from shutil import which
from typing import Optional

# ──────────── Frontend detection ───────────────────────────────────────────


@dataclass
class FrontendSpec:
    framework: str                 # "streamlit" | "node" | "none"
    entry: Optional[Path]
    pages: list[str]               # URL paths to visit (always includes "/")
    cwd: Path
    env: dict[str, str]


_STREAMLIT_CANDIDATES = [
    "streamlit_app.py",
    "app.py",
    "main.py",
    "src/streamlit_app.py",
    "src/app.py",
    "src/ui/app.py",
    "src/ui/streamlit_app.py",
]


def _has_streamlit_import(path: Path) -> bool:
    try:
        head = path.read_text(errors="replace")[:4000]
    except OSError:
        return False
    return "import streamlit" in head or "from streamlit" in head


def find_streamlit_entry(root: Path) -> Optional[Path]:
    """Return the most likely Streamlit app entry file."""
    for rel in _STREAMLIT_CANDIDATES:
        p = root / rel
        if p.exists() and _has_streamlit_import(p):
            return p
    # Fallback scan — any *.py at root / src / src/ui that imports streamlit
    # (but never inside a `pages/` dir, those are sub-pages, not entries)
    for candidate in list(root.glob("*.py")) + list(root.glob("src/*.py")) + list(
        root.glob("src/ui/*.py")
    ):
        if "pages" in candidate.parts or "tests" in candidate.parts:
            continue
        if _has_streamlit_import(candidate):
            return candidate
    return None


def discover_streamlit_pages(entry: Path) -> list[str]:
    """Derive URL paths for a Streamlit multi-page app.

    Streamlit scans a sibling ``pages/`` directory and converts each file
    name into a URL by stripping a leading digit prefix and the ``.py``
    extension: ``1_Run_Evaluation.py`` → ``/Run_Evaluation``.
    """
    pages = ["/"]
    pages_dir = entry.parent / "pages"
    if not pages_dir.is_dir():
        return pages
    for p in sorted(pages_dir.glob("*.py")):
        if p.name.startswith("_"):
            continue
        stem = re.sub(r"^\d+[_\- ]*", "", p.stem)
        pages.append(f"/{stem}")
    return pages


def detect_frontend(root: Path) -> FrontendSpec:
    entry = find_streamlit_entry(root)
    if entry:
        return FrontendSpec(
            framework="streamlit",
            entry=entry,
            pages=discover_streamlit_pages(entry),
            cwd=root,
            env={"PYTHONPATH": str(root)},
        )
    pkg = root / "package.json"
    if pkg.exists():
        try:
            data = json.loads(pkg.read_text())
            scripts = data.get("scripts") or {}
            if scripts.get("dev") or scripts.get("start"):
                return FrontendSpec(
                    framework="node",
                    entry=pkg,
                    pages=["/"],
                    cwd=root,
                    env={},
                )
        except (OSError, json.JSONDecodeError):
            pass
    return FrontendSpec("none", None, [], root, {})


# ──────────── Port + service lifecycle ─────────────────────────────────────


def find_free_port(start: int = 8501, end: int = 8600) -> int:
    for port in range(start, end):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"No free port in {start}-{end}")


def _find_bin(name: str) -> str:
    found = which(name)
    if found:
        return found
    for candidate in (
        Path.home() / "Library/Python/3.9/bin" / name,
        Path.home() / ".local/bin" / name,
        Path(f"/opt/homebrew/bin/{name}"),
    ):
        if candidate.exists():
            return str(candidate)
    raise RuntimeError(f"{name} not found in PATH or common locations")


def start_streamlit(
    spec: FrontendSpec, port: int, log_path: Path
) -> subprocess.Popen:
    streamlit_bin = _find_bin("streamlit")
    cmd = [
        streamlit_bin,
        "run",
        str(spec.entry),
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--server.runOnSave",
        "false",
        "--browser.gatherUsageStats",
        "false",
    ]
    env = os.environ.copy()
    env.update(spec.env)
    log_fh = log_path.open("wb")
    return subprocess.Popen(
        cmd,
        cwd=str(spec.cwd),
        env=env,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def wait_for_ready(port: int, timeout: int) -> bool:
    import urllib.error
    import urllib.request

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(
                f"http://localhost:{port}/", timeout=1
            ) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError):
            pass
        time.sleep(1)
    return False


def _terminate(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=3)
            return
        except subprocess.TimeoutExpired:
            pass
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            proc.terminate()
        except OSError:
            pass


# ──────────── Page health checks ───────────────────────────────────────────


# Patterns that indicate unrendered HTML appearing as plain text.
# Kept narrow (must include class= / style= / href=) to avoid flagging
# legitimate `<` characters in documentation code blocks.
_HTML_LEAK_PATTERNS = [
    re.compile(
        r"<(span|div|a|p|h[1-6]|section|article)\s+[^>]*(class|style|href)="
    ),
]

_TRACEBACK_MARKERS = (
    "Traceback (most recent call last)",
    "ModuleNotFoundError",
    "ImportError",
    "NameError:",
    "AttributeError:",
    "TypeError:",
    "SyntaxError:",
    "KeyError:",
    "IndentationError",
)

# Streamlit emits these 404s on sub-pages but they do not break rendering.
_BENIGN_404_PATTERNS = [
    re.compile(r"/_stcore/(health|host-config)"),
    re.compile(r"/favicon\.ico"),
]

# JS snippet executed inside the page to extract body text with code blocks
# removed — this is what shields the Documentation page from false positives
# when it legitimately displays HTML code examples inside <code> / <pre>.
_EXTRACT_TEXT_JS = """
() => {
    const clone = document.body.cloneNode(true);
    const codeSelectors = [
        'code', 'pre',
        '.stCodeBlock', '[data-testid="stCodeBlock"]',
        '.language-html', '.highlight'
    ];
    clone.querySelectorAll(codeSelectors.join(',')).forEach(n => n.remove());
    return clone.innerText || '';
}
"""


@dataclass
class PageResult:
    path: str
    url: str
    http_status: Optional[int] = None
    traceback_snippets: list[str] = field(default_factory=list)
    html_leaks: list[str] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    failed_requests: list[dict] = field(default_factory=list)
    screenshot: Optional[str] = None

    @property
    def passed(self) -> bool:
        return not (
            self.traceback_snippets
            or self.html_leaks
            or self.console_errors
            or self.failed_requests
        ) and self.http_status == 200


def _is_benign_404(url: str) -> bool:
    return any(p.search(url) for p in _BENIGN_404_PATTERNS)


def check_page(pw_page, base_url: str, path: str, screenshots_dir: Path) -> PageResult:
    result = PageResult(path=path, url=base_url + path)

    console_errors: list[str] = []
    failed_requests: list[dict] = []

    def _on_console(msg) -> None:
        if msg.type != "error":
            return
        text = msg.text or ""
        # Browser-emitted "Failed to load resource: ..." messages are shadow
        # events for HTTP 4xx/5xx responses. Trust the response listener
        # (which already whitelists /_stcore/health etc.) and skip these
        # so we don't double-count benign 404s as console errors.
        if text.startswith("Failed to load resource"):
            return
        console_errors.append(text[:500])

    def _on_response(response) -> None:
        if response.status >= 400 and not _is_benign_404(response.url):
            failed_requests.append(
                {"url": response.url, "status": response.status}
            )

    pw_page.on("console", _on_console)
    pw_page.on("response", _on_response)

    try:
        resp = pw_page.goto(result.url, wait_until="networkidle", timeout=20000)
        result.http_status = resp.status if resp else None
    except Exception as exc:  # playwright TimeoutError etc. — treat as nav failure
        result.traceback_snippets.append(f"navigation error: {exc}")
        return result

    # Allow Streamlit scripts to execute and render
    pw_page.wait_for_timeout(2500)

    try:
        body_text = pw_page.evaluate(_EXTRACT_TEXT_JS) or ""
    except Exception:
        try:
            body_text = pw_page.inner_text("body")
        except Exception:
            body_text = ""

    for marker in _TRACEBACK_MARKERS:
        idx = body_text.find(marker)
        if idx != -1:
            snippet = body_text[max(0, idx - 60) : idx + 320].replace("\n", " ")
            result.traceback_snippets.append(f"[{marker}] {snippet.strip()}")
            break  # one traceback is enough to fail

    seen_leaks: set[str] = set()
    for pattern in _HTML_LEAK_PATTERNS:
        for match in pattern.finditer(body_text):
            snippet = body_text[
                max(0, match.start() - 20) : match.end() + 60
            ].replace("\n", " ")
            key = snippet[:120]
            if key in seen_leaks:
                continue
            seen_leaks.add(key)
            result.html_leaks.append(snippet[:200])
            if len(result.html_leaks) >= 5:
                break
        if result.html_leaks:
            break

    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", path.strip("/") or "index")
    screenshot_path = screenshots_dir / f"{safe_name}.png"
    try:
        pw_page.screenshot(path=str(screenshot_path), full_page=True)
        result.screenshot = str(screenshot_path)
    except Exception:
        pass

    result.console_errors = console_errors
    result.failed_requests = failed_requests
    return result


# ──────────── Main orchestration ───────────────────────────────────────────


def _parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-dir", default=".", help="Project root (default: .)")
    ap.add_argument("--port-start", type=int, default=8501)
    ap.add_argument(
        "--report", default="/tmp/frontend-smoke.json", help="JSON report path"
    )
    ap.add_argument(
        "--screenshots-dir", default="/tmp/frontend-smoke-shots"
    )
    ap.add_argument(
        "--pid-file",
        default=None,
        help="Write '<pid> <port>' here on PASS and leave service running",
    )
    ap.add_argument(
        "--skip-if-no-frontend",
        action="store_true",
        help="Exit 0 with SMOKE_PASS when no frontend framework is detected",
    )
    ap.add_argument(
        "--timeout",
        type=int,
        default=45,
        help="Seconds to wait for the service to become ready",
    )
    return ap.parse_args(argv)


def _print_fail_details(failed: list[PageResult]) -> None:
    for r in failed:
        print(f"  FAIL {r.path} (http={r.http_status}):")
        for t in r.traceback_snippets:
            print(f"    traceback: {t[:200]}")
        for h in r.html_leaks:
            print(f"    html_leak: {h[:200]}")
        for e in r.console_errors:
            print(f"    console:   {e[:200]}")
        for f in r.failed_requests:
            print(f"    net:       {f}")


def _summarize_failures(failed: list[PageResult]) -> str:
    reasons = []
    if any(r.traceback_snippets for r in failed):
        reasons.append("python traceback in page")
    if any(r.html_leaks for r in failed):
        reasons.append("raw HTML leak (missing unsafe_allow_html?)")
    if any(r.console_errors for r in failed):
        reasons.append("console errors")
    if any(r.failed_requests for r in failed):
        reasons.append("failed network requests")
    if not reasons:
        reasons.append("unknown failure")
    return "; ".join(reasons)


def main(argv: Optional[list[str]] = None) -> int:
    args = _parse_args(argv if argv is not None else sys.argv[1:])

    root = Path(args.project_dir).resolve()
    screenshots_dir = Path(args.screenshots_dir)
    screenshots_dir.mkdir(parents=True, exist_ok=True)

    pid_file: Optional[Path] = None
    if args.pid_file:
        pid_file = Path(args.pid_file)
    elif os.environ.get("HARNESS_SERVICE_PID_FILE"):
        pid_file = Path(os.environ["HARNESS_SERVICE_PID_FILE"])

    spec = detect_frontend(root)
    if spec.framework == "none":
        print(f"[frontend-smoke] no frontend framework detected in {root}")
        if args.skip_if_no_frontend:
            print("SMOKE_PASS (no frontend to check)")
            return 0
        print("SMOKE_FAIL: no frontend framework detected")
        return 2

    print(f"[frontend-smoke] framework={spec.framework} entry={spec.entry}")
    print(f"[frontend-smoke] pages to check: {spec.pages}")

    port = find_free_port(args.port_start)
    log_path = Path(f"/tmp/frontend-smoke-{port}.log")
    print(f"[frontend-smoke] starting on port {port}, log={log_path}")

    if spec.framework != "streamlit":
        print(f"SMOKE_FAIL: framework '{spec.framework}' not yet supported")
        return 2

    try:
        proc = start_streamlit(spec, port, log_path)
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"[frontend-smoke] failed to start service: {exc}")
        print(f"SMOKE_FAIL: {exc}")
        return 2

    service_killed = False
    try:
        if not wait_for_ready(port, args.timeout):
            tail = ""
            if log_path.exists():
                tail = log_path.read_text(errors="replace")[-2000:]
            print(f"[frontend-smoke] service not ready in {args.timeout}s")
            print(f"[frontend-smoke] log tail:\n{tail}")
            _terminate(proc)
            service_killed = True
            print("SMOKE_FAIL: service failed to start")
            return 2

        print(f"[frontend-smoke] service ready at http://localhost:{port}/")

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            _terminate(proc)
            service_killed = True
            print(
                "[frontend-smoke] playwright not installed — "
                "run: pip3 install --user playwright && playwright install chromium"
            )
            print("SMOKE_FAIL: playwright not installed")
            return 2

        base_url = f"http://localhost:{port}"
        results: list[PageResult] = []
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            ctx = browser.new_context()
            for path in spec.pages:
                pw_page = ctx.new_page()
                try:
                    result = check_page(pw_page, base_url, path, screenshots_dir)
                finally:
                    pw_page.close()
                results.append(result)
            browser.close()

        passed = [r for r in results if r.passed]
        failed = [r for r in results if not r.passed]

        report = {
            "framework": spec.framework,
            "entry": str(spec.entry),
            "root": str(root),
            "port": port,
            "base_url": base_url,
            "pages_checked": len(results),
            "pages_passed": len(passed),
            "pages_failed": len(failed),
            "results": [asdict(r) for r in results],
        }
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(
            json.dumps(report, indent=2, ensure_ascii=False)
        )

        print(f"\n[frontend-smoke] report: {args.report}")
        print(
            f"[frontend-smoke] pages: {len(passed)} PASS, {len(failed)} FAIL"
        )
        _print_fail_details(failed)

        if failed:
            _terminate(proc)
            service_killed = True
            print(f"SMOKE_FAIL: {_summarize_failures(failed)}")
            return 1

        if pid_file:
            pid_file.parent.mkdir(parents=True, exist_ok=True)
            pid_file.write_text(f"{proc.pid} {port}\n")
            print(f"[frontend-smoke] service PID {proc.pid} written to {pid_file}")
            print(f"[frontend-smoke] service kept running at {base_url}")
        else:
            _terminate(proc)
            service_killed = True

        print(f"SMOKE_PASS {base_url}")
        return 0
    finally:
        if not service_killed and not pid_file:
            _terminate(proc)


if __name__ == "__main__":
    sys.exit(main())
