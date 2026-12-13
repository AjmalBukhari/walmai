"""WalmAI browser — WalmAI's own browser engine, powered by Obscura.

Product rule: web search and browsing never leave WalmAI — no external
browser is ever launched, on desktop or mobile. The engine is
`obscura` (https://github.com/h4ckf0r0day/obscura, Apache-2.0): a Rust
headless browser with a real V8 JavaScript engine, real rendering and a
real network stack. Web search runs against Bing *through the engine
itself* (JS-rendered result extraction), and page visits return the
engine's own markdown/text/HTML rendering.

Everything here is honest: when the engine binary is missing, every
endpoint reports that plainly and the UI offers a real download (with
progress and SHA-256 verification when the release publishes checksums).
Nothing is faked, and no network access happens at startup.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

ENGINE_NAME = "obscura"
ENGINE_LICENSE = "Apache-2.0 (h4ckf0r0day/obscura)"
#: Pinned fallback if the GitHub releases API is unreachable.
FALLBACK_TAG = "v0.2.9"
RELEASES_API = "https://api.github.com/repos/h4ckf0r0day/obscura/releases/latest"

#: Bing wraps result URLs in a redirect; the real URL is base64 after "a1".
_BING_REDIRECT_HOST = "bing.com/ck/a"

#: JS evaluated inside the engine on a Bing search page to pull structured
#: results out of the live DOM (titles, real hrefs, snippets).
_SEARCH_EVAL_JS = (
    "JSON.stringify(Array.from(document.querySelectorAll('li.b_algo'))"
    ".slice(0,{limit}).map(function(li){{"
    "var a=li.querySelector('h2 a');"
    "var s=li.querySelector('.b_caption p,.b_lineclamp2,.b_lineclamp4,.b_paractl');"
    "return {{t:a?a.textContent.trim():'',h:a?a.href:'',s:s?s.textContent.trim():''}}"
    "}}))"
)


class BrowserError(Exception):
    """Honest failure with an HTTP status the routes should surface."""

    def __init__(self, message: str, status: int = 503) -> None:
        super().__init__(message)
        self.status = status


def tools_dir() -> Path:
    from walmai.config import walmai_home

    d = walmai_home() / "tools" / "obscura"
    d.mkdir(parents=True, exist_ok=True)
    return d


def engine_path() -> Path:
    exe = "obscura.exe" if os.name == "nt" else "obscura"
    return tools_dir() / exe


def version_file() -> Path:
    return tools_dir() / "version.txt"


def _platform_asset() -> tuple[str, bool]:
    """Return (asset filename, is_zip) for the current platform."""
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "windows":
        return "obscura-x86_64-windows.zip", True
    if system == "darwin":
        arch = "aarch64" if machine in ("arm64", "aarch64") else "x86_64"
        return f"obscura-{arch}-macos.tar.gz", False
    arch = "aarch64" if machine in ("aarch64", "arm64", "armv7l") else "x86_64"
    return f"obscura-{arch}-linux.tar.gz", False


def decode_bing_url(href: str) -> str:
    """Unwrap a Bing ``/ck/a`` redirect to the real destination URL.

    Bing encodes the target as base64 after an ``a1`` prefix in the ``u``
    query parameter. Anything unexpected falls back to the original href —
    honest, never lossy.
    """
    try:
        if not href or _BING_REDIRECT_HOST not in href:
            return href
        parts = urllib.parse.urlparse(href)
        qs = urllib.parse.parse_qs(parts.query)
        u = (qs.get("u") or [""])[0]
        if not u.startswith("a1"):
            return href
        u = u[2:]
        u += "=" * (-len(u) % 4)
        decoded = base64.b64decode(u).decode("utf-8", "replace")
        if decoded.startswith(("http://", "https://")):
            return decoded
        return href
    except Exception:  # noqa: BLE001 — fallback keeps the original href
        return href


class BrowserService:
    """Singleton owning the Obscura engine lifecycle (download/run)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._dl_state = {
            "active": False,
            "done": False,
            "error": "",
            "bytes": 0,
            "total": 0,
            "verified": False,
        }

    # -- engine state ------------------------------------------------------------

    def installed(self) -> bool:
        try:
            return engine_path().stat().st_size > 0
        except OSError:
            return False

    def engine_version(self) -> str:
        try:
            return version_file().read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    def status(self) -> dict:
        path = engine_path()
        with self._lock:
            dl = dict(self._dl_state)
        size = 0
        try:
            size = path.stat().st_size
        except OSError:
            pass
        return {
            "installed": size > 0,
            "engine": ENGINE_NAME,
            "version": self.engine_version(),
            "path": str(path),
            "size": size,
            "license": ENGINE_LICENSE,
            "download_active": dl["active"],
            "download_done": dl["done"],
            "download_error": dl["error"],
            "download_bytes": dl["bytes"],
            "download_total": dl["total"],
            "download_verified": dl["verified"],
            "source": "https://github.com/h4ckf0r0day/obscura",
        }

    # -- engine download -----------------------------------------------------------

    def download_engine(self) -> None:
        """Fetch the engine archive in a background thread (idempotent)."""
        with self._lock:
            if self._dl_state["active"]:
                return
            self._dl_state = {
                "active": True,
                "done": False,
                "error": "",
                "bytes": 0,
                "total": 0,
                "verified": False,
            }

        def _run_download() -> None:
            try:
                self._download_impl()
                with self._lock:
                    self._dl_state.update(active=False, done=True, error="")
            except Exception as exc:  # noqa: BLE001 — surface honestly
                with self._lock:
                    self._dl_state.update(active=False, done=False, error=str(exc))

        threading.Thread(target=_run_download, daemon=True, name="obscura-dl").start()

    def _download_impl(self) -> None:
        asset_name, is_zip = _platform_asset()
        tag, assets = self._resolve_release()
        url = None
        for asset in assets:
            if asset.get("name") == asset_name:
                url = asset.get("browser_download_url")
                break
        if not url:
            # API reachable but the asset is missing (odd platform): use the
            # pinned fallback URL shape.
            url = (
                f"https://github.com/h4ckf0r0day/obscura/releases/download/"
                f"{FALLBACK_TAG}/{asset_name}"
            )

        dest_dir = tools_dir()
        archive = dest_dir / (asset_name + ".part")
        self._download_with_progress(url, archive)

        # Checksum verification against the release SHA256SUMS (best effort:
        # if the sums file is unreachable the install proceeds, reported as
        # unverified — honest state, never silently claimed).
        sha_verified = False
        sums_url = None
        for asset in assets:
            if asset.get("name") == "SHA256SUMS":
                sums_url = asset.get("browser_download_url")
                break
        if sums_url:
            try:
                sums_text = self._http_get(sums_url).decode("utf-8", "replace")
                expected = ""
                for line in sums_text.splitlines():
                    line = line.strip()
                    if not line:
                        continue
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].lstrip("*") == asset_name:
                        expected = parts[0].lower()
                        break
                if expected:
                    actual = self._sha256_file(archive)
                    if actual != expected:
                        archive.unlink(missing_ok=True)
                        raise BrowserError(
                            "SHA-256 verification failed for the downloaded "
                            "engine archive — refusing to install it."
                        )
                    sha_verified = True
            except BrowserError:
                raise
            except Exception:
                sha_verified = False  # sums unavailable; stay honest-unverified

        with self._lock:
            self._dl_state["verified"] = sha_verified

        if is_zip:
            import zipfile

            with zipfile.ZipFile(archive) as zf:
                zf.extractall(dest_dir)
        else:
            import tarfile

            with tarfile.open(archive) as tf:
                try:
                    tf.extractall(dest_dir, filter="data")
                except TypeError:  # pragma: no cover — older pythons
                    tf.extractall(dest_dir)

        archive.unlink(missing_ok=True)
        version_file().write_text(tag, encoding="utf-8")

    def _resolve_release(self) -> tuple[str, list[dict]]:
        """Return (tag, assets) from the GitHub releases API, with fallback."""
        try:
            data = json.loads(
                self._http_get(RELEASES_API, timeout=20).decode("utf-8", "replace")
            )
            tag = str(data.get("tag_name") or FALLBACK_TAG)
            assets = data.get("assets") or []
            if isinstance(assets, list) and assets:
                return tag, assets
        except Exception:
            pass  # honest fallback below
        return FALLBACK_TAG, []

    @staticmethod
    def _http_get(url: str, timeout: int = 60) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": "WalmAI"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()

    def _download_with_progress(self, url: str, dest: Path) -> None:
        """Stream *url* to *dest* while tracking progress for the UI."""
        req = urllib.request.Request(url, headers={"User-Agent": "WalmAI"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            with self._lock:
                self._dl_state["total"] = total
            digest = hashlib.sha256()
            with open(dest, "wb") as fh:
                received = 0
                while True:
                    chunk = resp.read(1 << 16)
                    if not chunk:
                        break
                    fh.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
                    with self._lock:
                        self._dl_state["bytes"] = received

    @staticmethod
    def _sha256_file(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            while True:
                chunk = fh.read(1 << 20)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()

    # -- engine execution ----------------------------------------------------------------

    def _run(self, args: list[str], timeout: float = 45.0) -> subprocess.CompletedProcess:
        exe = engine_path()
        if not exe.exists():
            raise BrowserError(
                "The Obscura browser engine is not installed yet. Use the "
                "Download button on the Browser page (about 73 MB, Apache-2.0)."
            )
        try:
            return subprocess.run(  # noqa: S603 — user-installed engine binary
                [str(exe), *args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise BrowserError(
                f"The Obscura engine timed out after {timeout:.0f}s."
            ) from exc
        except FileNotFoundError as exc:
            raise BrowserError(
                "The Obscura engine binary disappeared — download it again "
                "from the Browser page."
            ) from exc

    @staticmethod
    def _stderr_excerpt(cp: subprocess.CompletedProcess, limit: int = 300) -> str:
        text = (cp.stderr or "").strip()
        if not text:
            text = (cp.stdout or "").strip()
        return text[:limit] or f"engine exited with code {cp.returncode}"

    # -- public API ---------------------------------------------------------------------

    def search(self, query: str, limit: int = 10) -> dict:
        """Run a web search through the Obscura engine (Bing, JS-rendered)."""
        query = (query or "").strip()
        if not query:
            raise BrowserError("Empty search query.", status=400)
        limit = max(1, min(int(limit), 25))
        url = "https://www.bing.com/search?q=" + urllib.parse.quote_plus(query)
        js = _SEARCH_EVAL_JS.format(limit=limit)
        started = time.monotonic()
        cp = self._run(
            ["fetch", url, "--eval", js, "--timeout", "25",
             "--wait-until", "load", "--quiet"],
            timeout=40.0,
        )
        if cp.returncode != 0:
            raise BrowserError(
                "Search failed: " + self._stderr_excerpt(cp)
            )
        raw = (cp.stdout or "").strip()
        start = raw.find("[")
        end = raw.rfind("]")
        items: list = []
        if start != -1 and end > start:
            try:
                loaded = json.loads(raw[start : end + 1])
                if isinstance(loaded, list):
                    items = loaded
            except json.JSONDecodeError:
                items = []
        results = []
        for item in items:
            if not isinstance(item, dict):
                continue
            href = str(item.get("h") or "")
            if not href:
                continue
            results.append(
                {
                    "title": str(item.get("t") or href),
                    "url": decode_bing_url(href),
                    "snippet": str(item.get("s") or ""),
                }
            )
        return {
            "results": results,
            "engine": "bing",
            "via": ENGINE_NAME,
            "count": len(results),
            "ms": int((time.monotonic() - started) * 1000),
        }

    def fetch_page(self, url: str, fmt: str = "markdown") -> dict:
        """Fetch + render a page through the engine; returns honest content."""
        url = (url or "").strip()
        if not url:
            raise BrowserError("Empty URL.", status=400)
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise BrowserError(
                f"Only http(s) URLs can be opened in the WalmAI browser "
                f"(got scheme {parsed.scheme or 'none'!r}).",
                status=400,
            )
        if fmt not in ("markdown", "text", "html"):
            raise BrowserError(
                f"Unknown format {fmt!r} (use markdown, text or html).",
                status=400,
            )
        started = time.monotonic()
        # No --quiet here: the engine's stderr banner carries the final URL
        # and page title, which we parse honestly (fallback: blank title).
        cp = self._run(
            ["fetch", url, "--dump", fmt, "--timeout", "30",
             "--wait-until", "load", "--allow-private-network"],
            timeout=45.0,
        )
        ms = int((time.monotonic() - started) * 1000)
        if cp.returncode != 0:
            raise BrowserError("Page fetch failed: " + self._stderr_excerpt(cp))
        content = cp.stdout or ""
        truncated = False
        limit = 4 * 1024 * 1024
        if len(content) > limit:
            content = content[:limit]
            truncated = True
        title = self._title_from_banner(cp.stderr or "")
        return {
            "url": url,
            "title": title,
            "format": fmt,
            "content": content,
            "truncated": truncated,
            "ms": ms,
        }

    @staticmethod
    def _title_from_banner(stderr: str) -> str:
        """Parse ``Page loaded: <url> - "<title>"`` from the engine banner."""
        match = re.search(r'Page loaded: .*? - "(.*)"\s*$', stderr, re.MULTILINE)
        if match:
            return match.group(1).strip()
        return ""

    def screenshot(self, url: str) -> bytes:
        """Render a page and return the engine's PNG screenshot."""
        url = (url or "").strip()
        if not url:
            raise BrowserError("Empty URL.", status=400)
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise BrowserError(
                f"Only http(s) URLs can be screenshotted "
                f"(got scheme {parsed.scheme or 'none'!r}).",
                status=400,
            )
        shot = tools_dir() / f"screenshot-{os.getpid()}-{time.time_ns()}.png"
        try:
            cp = self._run(
                ["fetch", url, "--screenshot", str(shot), "--timeout", "30",
                 "--wait-until", "load", "--quiet", "--allow-private-network"],
                timeout=45.0,
            )
            if cp.returncode != 0 or not shot.exists():
                raise BrowserError(
                    "Screenshot failed: " + self._stderr_excerpt(cp)
                )
            return shot.read_bytes()
        finally:
            try:
                shot.unlink(missing_ok=True)
            except OSError:
                pass


service = BrowserService()
