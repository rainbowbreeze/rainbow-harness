"""Decoupled ToonGod client for Surviving The Game as a Barbarian.

Uses Hermes's web_extract_tool for Cloudflare-protected HTML pages and direct
HTTP (urllib) with Referer/User-Agent headers for CDN image downloads.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import os
import re
import shutil
import sys
import time
import urllib.request
from collections.abc import Awaitable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from http.client import HTTPResponse
from pathlib import Path
from typing import Final, Protocol, TypedDict, cast

def _resolve_hermes_root() -> Path | None:
    """Locate the Hermes source root dynamically from the active Python or `hermes` on PATH."""
    # Collect both unresolved and resolved anchors because venv python binaries are often symlinks
    anchors: list[Path] = [
        Path(sys.executable),
        Path(sys.executable).resolve(),
        Path(sys.prefix),
    ]
    hermes_bin = shutil.which("hermes")
    if hermes_bin:
        hermes_path = Path(hermes_bin)
        anchors.append(hermes_path)
        anchors.append(hermes_path.resolve())

    seen: set[Path] = set()
    for anchor in anchors:
        for parent in (anchor, *anchor.parents):
            if parent in seen:
                continue
            seen.add(parent)
            if (parent / "tools" / "web_tools.py").is_file():
                return parent
    return None


_HERMES_ROOT: Final[Path | None] = _resolve_hermes_root()
if _HERMES_ROOT is not None and str(_HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT))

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


class WebExtractFn(Protocol):
    """Protocol matching Hermes's async web_extract_tool callable."""

    def __call__(self, urls: list[str]) -> Awaitable[str]:
        ...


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


def _load_web_extract_tool() -> WebExtractFn:
    """Dynamically import Hermes's web_extract_tool with clear error reporting."""
    try:
        module = importlib.import_module("tools.web_tools")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Unable to import Hermes 'tools.web_tools'. "
            "Ensure this script runs inside the Hermes Python environment."
        ) from exc

    tool_obj: object = getattr(module, "web_extract_tool", None)
    if not callable(tool_obj):
        raise RuntimeError(
            "Hermes module 'tools.web_tools' does not expose a callable 'web_extract_tool'."
        )
    # Runtime callable check succeeded; narrow to the expected async protocol
    return cast(WebExtractFn, tool_obj)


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


async def _extract_markdown(url: str, retries: int = 3) -> str:
    """Fetch page content via Hermes web_extract_tool with retry and full-file readback."""
    extractor = _load_web_extract_tool()
    last_err = "unknown error"

    for attempt in range(retries):
        try:
            raw: str = await extractor([url])
            payload: object = json.loads(raw)
            if not isinstance(payload, dict):
                last_err = "unexpected non-object JSON payload"
            else:
                payload_dict = cast(dict[object, object], payload)
                results_obj: object = payload_dict.get("results")
                if not isinstance(results_obj, list) or not results_obj:
                    last_err = "empty results"
                else:
                    results_list = cast(list[object], results_obj)
                    first_obj: object = results_list[0]
                    if not isinstance(first_obj, dict):
                        last_err = "malformed result entry"
                    else:
                        first_dict = cast(dict[object, object], first_obj)
                        err_val: object = first_dict.get("error")
                        if err_val:
                            last_err = str(err_val)
                        else:
                            content_obj: object = first_dict.get("content", "")
                            content = content_obj if isinstance(content_obj, str) else ""
                            # If web_extract truncated and stored full text on disk, read the full file
                            saved_match = re.search(r"Full text saved to:\s*(\S+)", content)
                            if saved_match:
                                saved_path = Path(saved_match.group(1))
                                if saved_path.is_file():
                                    content = saved_path.read_text(encoding="utf-8", errors="replace")
                            if content.strip():
                                return content
                            last_err = "blank extracted content"
        except Exception as exc:
            last_err = str(exc)

        if attempt < retries - 1:
            await asyncio.sleep(5 * (attempt + 1))

    raise RuntimeError(f"Failed to extract <{url}>: {last_err}")


async def fetch_available_chapters(series_url: str = SERIES_URL) -> list[ChapterInfo]:
    """Return all chapters listed on the series page, sorted ascending."""
    content = await _extract_markdown(series_url)
    seen: dict[str, ChapterInfo] = {}

    for match in CHAPTER_LINK_RE.finditer(content):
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
    content = await _extract_markdown(chapter_url)
    seen: set[str] = set()
    urls: list[str] = []

    for match in CDN_IMAGE_RE.finditer(content):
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
