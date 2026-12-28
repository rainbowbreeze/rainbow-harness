"""Generic fallback parser for common transcript header and filename formats."""

from __future__ import annotations

import re
from pathlib import Path

from kb_embeddings.parser.base import (
    BaseParser,
    EpisodeParseError,
    ParsedEpisode,
    normalize_iso_date,
    normalize_title,
    strip_bom_and_normalize_newlines,
)

# Format A: "[2026-11-26] Episode title" or "[20261126] Episode title"
_BRACKET_LINE_RE = re.compile(
    r"^\[(?P<date>\d{8}|\d{4}-\d{2}-\d{2})\]\s*(?P<title>.+)$"
)

# Format B: "2026-11-26 - Episode title" or "20261126 - Episode title"
_PREFIX_DATE_LINE_RE = re.compile(
    r"^(?P<date>\d{8}|\d{4}-\d{2}-\d{2})\s*[-–—|:]\s*(?P<title>.+)$"
)

# Format C: Key-value metadata block at top of file (Title/Titolo + Date/Data)
_KV_TITLE_RE = re.compile(r"^(?:title|titolo)\s*:\s*(?P<val>.+)$", re.IGNORECASE)
_KV_DATE_RE = re.compile(
    r"^(?:date|data)\s*:\s*(?P<val>\d{8}|\d{4}-\d{2}-\d{2})$", re.IGNORECASE
)

# Format D: Filename starting with date, e.g. "2026-11-26_episode-name.txt"
_FILENAME_DATE_RE = re.compile(
    r"^(?P<date>\d{8}|\d{4}-\d{2}-\d{2})[\s_-]+(?P<title>.+)$"
)


class GenericHeaderParser(BaseParser):
    """Fallback parser supporting bracket headers, key-value headers, or dated filenames."""

    def can_parse(self, file_path: Path, raw_text: str) -> bool:
        """Return True if any supported fallback metadata pattern is present."""
        normalized = strip_bom_and_normalize_newlines(raw_text)
        lines = [line.strip() for line in normalized.split("\n") if line.strip()]
        if not lines:
            return False

        first = lines[0]
        if _BRACKET_LINE_RE.match(first) or _PREFIX_DATE_LINE_RE.match(first):
            return True

        # Check first 6 non-empty lines for key-value Title + Date metadata.
        top_lines = lines[:6]
        has_title = any(_KV_TITLE_RE.match(line) for line in top_lines)
        has_date = any(_KV_DATE_RE.match(line) for line in top_lines)
        if has_title and has_date:
            return True

        return _FILENAME_DATE_RE.match(file_path.stem) is not None

    def parse(self, file_path: Path, raw_text: str, source: str) -> ParsedEpisode:
        """Parse transcript using the first matching fallback strategy."""
        normalized = strip_bom_and_normalize_newlines(raw_text)
        lines = normalized.split("\n")

        first_idx: int | None = None
        for idx, line in enumerate(lines):
            if line.strip():
                first_idx = idx
                break

        if first_idx is None:
            raise EpisodeParseError(f"File '{file_path}' is empty.")

        first_line = lines[first_idx].strip()

        # Strategy 1 & 2: Single-line dated header.
        for pattern in (_BRACKET_LINE_RE, _PREFIX_DATE_LINE_RE):
            match = pattern.match(first_line)
            if match is not None:
                episode_date = normalize_iso_date(match.group("date"))
                title = normalize_title(match.group("title"))
                body = "\n".join(lines[first_idx + 1 :]).strip()
                if not body:
                    raise EpisodeParseError(f"File '{file_path}' has an empty body.")
                return ParsedEpisode(
                    source=source.strip(),
                    episode_date=episode_date,
                    title=title,
                    text=body,
                )

        # Strategy 3: Key-value metadata block at top of file.
        found_title: str | None = None
        found_date: str | None = None
        body_start_idx = first_idx
        for idx in range(first_idx, min(len(lines), first_idx + 10)):
            stripped = lines[idx].strip()
            if not stripped:
                # Blank line terminates the metadata header block.
                body_start_idx = idx + 1
                break
            t_match = _KV_TITLE_RE.match(stripped)
            if t_match is not None:
                found_title = t_match.group("val")
                body_start_idx = idx + 1
                continue
            d_match = _KV_DATE_RE.match(stripped)
            if d_match is not None:
                found_date = d_match.group("val")
                body_start_idx = idx + 1
                continue
            # Stop scanning as soon as a non-metadata line appears.
            body_start_idx = idx
            break

        if found_title is not None and found_date is not None:
            episode_date = normalize_iso_date(found_date)
            title = normalize_title(found_title)
            body = "\n".join(lines[body_start_idx:]).strip()
            if not body:
                raise EpisodeParseError(f"File '{file_path}' has an empty body.")
            return ParsedEpisode(
                source=source.strip(),
                episode_date=episode_date,
                title=title,
                text=body,
            )

        # Strategy 4: Filename contains date and title; full file is the body.
        fn_match = _FILENAME_DATE_RE.match(file_path.stem)
        if fn_match is not None:
            episode_date = normalize_iso_date(fn_match.group("date"))
            raw_title = fn_match.group("title").replace("_", " ").replace("-", " ")
            title = normalize_title(raw_title)
            body = normalized.strip()
            if not body:
                raise EpisodeParseError(f"File '{file_path}' has an empty body.")
            return ParsedEpisode(
                source=source.strip(),
                episode_date=episode_date,
                title=title,
                text=body,
            )

        raise EpisodeParseError(
            f"Could not extract date and title from '{file_path}' using any known parser."
        )
