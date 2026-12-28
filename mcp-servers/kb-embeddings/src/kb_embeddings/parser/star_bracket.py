"""Parser for transcripts starting with '** [YYYYMMDD] <title> **'."""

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

# Matches headers such as:
# ** [20261126] 374. È il petrolio che muove i tuoi ETF ... **
# Also accepts optional ISO hyphens ([2026-11-26]) and optional trailing '**'.
_STAR_HEADER_RE = re.compile(
    r"^\*{2}\s*\[(?P<date>\d{8}|\d{4}-\d{2}-\d{2})\]\s*(?P<title>.+?)\s*(?:\*{2})?$"
)


class StarBracketDateParser(BaseParser):
    """Parse transcript files whose first non-empty line is '** [YYYYMMDD] Title **'."""

    def can_parse(self, file_path: Path, raw_text: str) -> bool:
        """Check whether the first non-empty line matches the star-bracket pattern."""
        del file_path  # Format is determined purely from header content.
        normalized = strip_bom_and_normalize_newlines(raw_text)
        for line in normalized.split("\n"):
            stripped = line.strip()
            if stripped:
                return _STAR_HEADER_RE.match(stripped) is not None
        return False

    def parse(self, file_path: Path, raw_text: str, source: str) -> ParsedEpisode:
        """Extract ISO date, normalized title, and cleaned body text."""
        normalized = strip_bom_and_normalize_newlines(raw_text)
        lines = normalized.split("\n")

        header_idx: int | None = None
        match: re.Match[str] | None = None
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if stripped:
                header_idx = idx
                match = _STAR_HEADER_RE.match(stripped)
                break

        if header_idx is None or match is None:
            raise EpisodeParseError(
                f"File '{file_path}' does not start with a valid '** [YYYYMMDD] Title **' header."
            )

        episode_date = normalize_iso_date(match.group("date"))
        title = normalize_title(match.group("title"))

        # Join all lines after the header and trim leading/trailing blank lines.
        body = "\n".join(lines[header_idx + 1 :]).strip()
        if not body:
            raise EpisodeParseError(f"File '{file_path}' has an empty transcript body.")

        return ParsedEpisode(
            source=source.strip(),
            episode_date=episode_date,
            title=title,
            text=body,
        )
