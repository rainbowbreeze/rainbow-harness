"""Decoupled ToonGod client for Surviving The Game as a Barbarian.

Uses a self-hosted Camofox REST server (${CRON_CAMOFOX_URL}) to bypass Cloudflare on
HTML pages and direct HTTP (urllib) with Referer/User-Agent headers for CDN
image downloads. Uses only the Python standard library.
"""
from __future__ import annotations

import asyncio
import atexit
import json
import os
import re
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from http.client import HTTPResponse
from pathlib import Path
from typing import Final, TypedDict, cast

# Series and CDN constants
SERIES_URL: Final[str] = "https://www.toongod.org/webtoon/surviving-the-game-as-a-barbarian/"
REFERER_URL: Final[str] = "https://www.toongod.org/"
CDN_IMAGE_RE: Final[re.Pattern[str]] = re.compile(
    r"https://i\.tngcdn\.com/manga_64402a515046c/[^)\s\"']+\.(?:jpg|jpeg|png|webp|gif)",
    re.IGNORECASE,
)
CHAPTER_LINK_RE: Final[re.Pattern[str]] = re.compile(
    r"https://www\.toongod\.org/webtoon/surviving-the-game-as-a-barbarian/(chapter-(\d+(?:-\d+)?))/?",
    re.IGNORECASE,
)
CHAPTER_LABEL_RE: Final[re.Pattern[str]] = re.compile(r"^\d+(?:-\d+)?$")
USER_AGENT: Final[str] = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

# Camofox timing and Cloudflare challenge detection constants
_CAMOFOX_HTTP_TIMEOUT_S: Final[float] = 45.0
_CF_WAIT_TIMEOUT_S: Final[float] = 30.0
_CF_POLL_INTERVAL_S: Final[float] = 1.5
_CF_TITLE_MARKERS: Final[tuple[str, ...]] = ("just a moment", "attention required")
_CF_BODY_MARKERS: Final[tuple[str, ...]] = (
    "performing security verification",
    "checking your browser",
    "verify you are human",
)


class ChapterInfo(TypedDict):
    """Structured metadata for a single chapter parsed from the series page."""

    label: str
    major: int
    minor: int
    slug: str
    folder: str
    url: str


class DownloadResult(TypedDict):
    """Aggregate statistics returned after downloading a chapter's panels."""

    downloaded: int
    expected: int
    bytes: int
    errors: list[str]


def _get_camofox_url() -> str:
    """Resolve the Camofox server base URL from the declared ${CRON_CAMOFOX_URL} env var."""
    # Read strictly from process environment (injected by Hermes or the cron gateway)
    url = os.environ.get("CRON_CAMOFOX_URL", "").strip().rstrip("/")
    if not url:
        raise RuntimeError(
            "Missing required environment variable CRON_CAMOFOX_URL. "
            "Set CRON_CAMOFOX_URL to your Camofox server endpoint (e.g. http://camofox-browser:9377)."
        )
    return url


def _camofox_headers() -> dict[str, str]:
    """Build standard JSON headers for self-hosted Camofox REST calls."""
    return {"Content-Type": "application/json", "Accept": "application/json"}


class _CamofoxSession:
    """Reusable ephemeral Camofox tab session that preserves Cloudflare clearance cookies."""

    def __init__(self) -> None:
        # Ephemeral user ID isolates cookies to this run and is deleted on close()
        self.user_id: str = f"manga_barbarian_{uuid.uuid4().hex[:10]}"
        self.session_key: str = "toongod_sync"
        self.tab_id: str | None = None
        self._opened: bool = False

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, object] | None = None,
        timeout: float = _CAMOFOX_HTTP_TIMEOUT_S,
    ) -> dict[str, object]:
        """Send a JSON REST request to Camofox and decode the JSON object response."""
        base_url = _get_camofox_url()
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            f"{base_url}{path}",
            data=body,
            headers=_camofox_headers(),
            method=method,
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as raw_resp:
                if not isinstance(raw_resp, HTTPResponse):
                    raise RuntimeError("Unexpected non-HTTP response from Camofox")
                raw_text = raw_resp.read().decode("utf-8", errors="replace").strip()
        except urllib.error.HTTPError:
            # Propagate HTTP errors unchanged so callers can inspect status codes (e.g. 404/410)
            raise
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Unable to reach Camofox at <{base_url}{path}>: {exc.reason}"
            ) from exc

        if not raw_text:
            return {}
        try:
            parsed: object = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Invalid JSON response from Camofox {method} {path}: {exc}"
            ) from exc
        if not isinstance(parsed, dict):
            raise RuntimeError(f"Unexpected non-object JSON response from Camofox {path}")
        parsed_dict = cast(dict[object, object], parsed)
        return {str(k): v for k, v in parsed_dict.items()}

    def navigate(self, url: str) -> None:
        """Open a tab on first navigation or reuse the existing tab to preserve cookies."""
        if self.tab_id is not None:
            try:
                self._request(
                    "POST",
                    f"/tabs/{self.tab_id}/navigate",
                    {"url": url, "userId": self.user_id},
                )
                return
            except urllib.error.HTTPError as exc:
                if exc.code not in (404, 410):
                    raise
                # Tab was reaped server-side; fall through and recreate
                self.tab_id = None

        data = self._request(
            "POST",
            "/tabs",
            {"userId": self.user_id, "listItemId": self.session_key, "url": url},
        )
        tab_id_obj = data.get("tabId")
        if not isinstance(tab_id_obj, str) or not tab_id_obj:
            raise RuntimeError(f"Camofox POST /tabs did not return a valid tabId: {data!r}")
        self.tab_id = tab_id_obj
        self._opened = True

    def evaluate(self, expression: str) -> object:
        """Evaluate a JavaScript expression in the active tab and return its decoded result."""
        if not self.tab_id:
            raise RuntimeError("Cannot evaluate JavaScript before opening a Camofox tab")
        data = self._request(
            "POST",
            f"/tabs/{self.tab_id}/evaluate",
            {"expression": expression, "userId": self.user_id},
        )
        return data.get("result")

    def wait_for_cloudflare(self, timeout_s: float = _CF_WAIT_TIMEOUT_S) -> None:
        """Poll the active tab until any Cloudflare JS challenge finishes resolving."""
        deadline = time.monotonic() + timeout_s
        probe_js = (
            "JSON.stringify({"
            "title: (document.title || '').toLowerCase(),"
            "body: ((document.body && document.body.innerText) || '').slice(0, 400).toLowerCase(),"
            "ready: document.readyState || ''"
            "})"
        )
        while True:
            raw = self.evaluate(probe_js)
            title = ""
            body = ""
            if isinstance(raw, str) and raw.startswith("{"):
                try:
                    info_obj: object = json.loads(raw)
                    if isinstance(info_obj, dict):
                        info = cast(dict[object, object], info_obj)
                        title = str(info.get("title") or "")
                        body = str(info.get("body") or "")
                except json.JSONDecodeError:
                    pass
            elif isinstance(raw, dict):
                info = cast(dict[object, object], raw)
                title = str(info.get("title") or "")
                body = str(info.get("body") or "")

            in_challenge = any(m in title for m in _CF_TITLE_MARKERS) or any(
                m in body for m in _CF_BODY_MARKERS
            )
            if not in_challenge and (title or body):
                return
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"Cloudflare challenge did not resolve within {int(timeout_s)}s (title={title!r})"
                )
            time.sleep(_CF_POLL_INTERVAL_S)

    def close(self) -> None:
        """Delete the ephemeral Camofox session on the server (best-effort)."""
        if not self._opened:
            return
        try:
            self._request("DELETE", f"/sessions/{self.user_id}", timeout=10.0)
        except Exception:
            pass
        finally:
            self.tab_id = None
            self._opened = False


_SESSION: _CamofoxSession | None = None


def _get_session() -> _CamofoxSession:
    """Return the process-wide reusable Camofox session, creating it lazily."""
    global _SESSION
    if _SESSION is None:
        _SESSION = _CamofoxSession()
    return _SESSION


def close_camofox_session() -> None:
    """Close and release the reusable Camofox session if one was opened."""
    global _SESSION
    if _SESSION is not None:
        _SESSION.close()
        _SESSION = None


atexit.register(close_camofox_session)


def parse_chapter_sort_key(label: str) -> tuple[int, int]:
    """Convert a chapter label like '175' or '175-5' into a sortable (major, minor) tuple."""
    cleaned = label.strip()
    if not CHAPTER_LABEL_RE.match(cleaned):
        raise ValueError(
            f"Invalid chapter label {label!r}: expected digits like '175' or '175-5'."
        )
    parts = cleaned.split("-")
    major = int(parts[0])
    minor = int(parts[1]) if len(parts) > 1 else 0
    return (major, minor)


def chapter_folder_name(label: str) -> str:
    """Format folder name per ${BRAIN_MANGA_PATH}/AGENTS.md: chapter-001, chapter-175, chapter-175-5."""
    # Validate the label before formatting the folder name
    major, _ = parse_chapter_sort_key(label)
    parts = label.strip().split("-")
    prefix = f"chapter-{major:03d}" if major < 1000 else f"chapter-{major}"
    if len(parts) > 1:
        return f"{prefix}-{'-'.join(parts[1:])}"
    return prefix


def is_valid_image(data: bytes) -> bool:
    """Validate downloaded bytes via image magic headers (supports tiny WebP panels)."""
    if len(data) < 12:
        return False
    if data[:3] == b"\xff\xd8\xff":  # JPEG
        return True
    if data[:8] == b"\x89PNG\r\n\x1a\n":  # PNG
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":  # WebP
        return True
    if data[:6] in (b"GIF87a", b"GIF89a"):  # GIF
        return True
    return False


def _decode_str_list(raw: object) -> list[str]:
    """Decode a Camofox /evaluate result into a flat list of stripped strings."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return [raw.strip()] if raw.strip() else []
    if isinstance(raw, list):
        raw_list = cast(list[object], raw)
        return [str(item).strip() for item in raw_list if isinstance(item, str) and item.strip()]
    return []


def _fetch_dom_list_sync(url: str, js_expression: str, retries: int = 3) -> list[str]:
    """Navigate Camofox to url, wait for Cloudflare clearance, and extract a JS string list."""
    last_err = "unknown error"
    for attempt in range(retries):
        try:
            session = _get_session()
            session.navigate(url)
            session.wait_for_cloudflare()
            values = _decode_str_list(session.evaluate(js_expression))
            if values:
                return values
            last_err = "empty DOM extraction result"
        except Exception as exc:
            last_err = str(exc)
            # Reset the session on failure so the next retry starts with a fresh tab
            close_camofox_session()

        if attempt < retries - 1:
            time.sleep(3 * (attempt + 1))

    raise RuntimeError(f"Failed to extract <{url}> via Camofox: {last_err}")


async def fetch_available_chapters(series_url: str = SERIES_URL) -> list[ChapterInfo]:
    """Return all chapters listed on the series page, sorted ascending."""
    js_expr = (
        "JSON.stringify("
        "[...document.querySelectorAll('a[href*=\"/chapter-\"]')]"
        ".map(a => (a.href || '').trim())"
        ".filter(Boolean)"
        ")"
    )
    hrefs = await asyncio.to_thread(_fetch_dom_list_sync, series_url, js_expr)
    seen: dict[str, ChapterInfo] = {}

    for href in hrefs:
        match = CHAPTER_LINK_RE.search(href)
        if not match:
            continue
        slug = match.group(1).lower()
        label = match.group(2)
        if label not in seen:
            major, minor = parse_chapter_sort_key(label)
            seen[label] = ChapterInfo(
                label=label,
                major=major,
                minor=minor,
                slug=slug,
                folder=chapter_folder_name(label),
                url=f"{series_url.rstrip('/')}/{slug}/",
            )

    if not seen:
        raise RuntimeError(f"No chapter links found on series page: <{series_url}>")
    return sorted(seen.values(), key=lambda c: (c["major"], c["minor"]))


async def fetch_chapter_image_urls(chapter_url: str) -> list[str]:
    """Return deduplicated CDN image URLs for a chapter in exact reading order."""
    js_expr = (
        "JSON.stringify("
        "[...document.querySelectorAll('img')]"
        ".map(i => (i.getAttribute('data-src') || i.getAttribute('src') || '').trim())"
        ".filter(Boolean)"
        ")"
    )
    candidates = await asyncio.to_thread(_fetch_dom_list_sync, chapter_url, js_expr)
    seen: set[str] = set()
    urls: list[str] = []

    for candidate in candidates:
        match = CDN_IMAGE_RE.search(candidate)
        if not match:
            continue
        img_url = match.group(0)
        if img_url not in seen:
            seen.add(img_url)
            urls.append(img_url)

    if not urls:
        raise RuntimeError(f"No chapter images found on <{chapter_url}>")
    return urls


def download_image(url: str, dest_path: Path, retries: int = 3) -> tuple[bool, int, str | None]:
    """Download a single image from the CDN with magic-byte verification."""
    req = urllib.request.Request(
        url,
        headers={
            "Referer": REFERER_URL,
            "User-Agent": USER_AGENT,
        },
    )
    last_err = "unknown error"

    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=30) as raw_resp:
                if not isinstance(raw_resp, HTTPResponse):
                    raise RuntimeError("Unexpected non-HTTP response object")
                if raw_resp.status != 200:
                    raise RuntimeError(f"HTTP {raw_resp.status}")
                data: bytes = raw_resp.read()
                if not is_valid_image(data):
                    raise RuntimeError(f"Invalid image header ({len(data)} bytes)")
                # Write atomically via a temporary file to prevent partial panels on interruption
                tmp_path = dest_path.with_suffix(dest_path.suffix + ".tmp")
                tmp_path.write_bytes(data)
                os.replace(tmp_path, dest_path)
                return True, len(data), None
        except Exception as exc:
            last_err = str(exc)
            if attempt < retries - 1:
                time.sleep(2 * (attempt + 1))

    return False, 0, last_err


def download_chapter_images(
    img_urls: Sequence[str],
    out_dir: Path,
    max_workers: int = 6,
) -> DownloadResult:
    """Download all chapter images sequentially numbered into out_dir."""
    out_dir.mkdir(parents=True, exist_ok=True)
    tasks: list[tuple[str, Path]] = []
    for idx, url in enumerate(img_urls, start=1):
        ext = Path(url.split("?")[0]).suffix.lower() or ".jpg"
        tasks.append((url, out_dir / f"{idx:03d}{ext}"))

    ok = 0
    total_bytes = 0
    errors: list[str] = []

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map: dict[Future[tuple[bool, int, str | None]], str] = {
            pool.submit(download_image, url, dest): url for url, dest in tasks
        }
        for fut in as_completed(future_map):
            success, nbytes, err = fut.result()
            if success:
                ok += 1
                total_bytes += nbytes
            else:
                errors.append(f"<{future_map[fut]}>: {err}")

    return DownloadResult(
        downloaded=ok,
        expected=len(img_urls),
        bytes=total_bytes,
        errors=errors,
    )
