"""Base parser interfaces and shared normalization utilities."""

from __future__ import annotations

import datetime as dt
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path


class EpisodeParseError(ValueError):
    """Raised when a transcript file cannot be parsed into metadata and body."""


@dataclass(frozen=True)
class ParsedEpisode:
    """Normalized representation of a single parsed transcript episode."""

    source: str
    episode_date: str  # Strict ISO format: YYYY-MM-DD
    title: str
    text: str


# Precompiled whitespace normalizer for episode titles.
_MULTI_SPACE_RE = re.compile(r"\s+")


def normalize_title(raw_title: str) -> str:
    """Collapse repeated whitespace and strip surrounding punctuation artifacts."""
    cleaned = _MULTI_SPACE_RE.sub(" ", raw_title).strip()
    if not cleaned:
        raise EpisodeParseError("Episode title is empty after normalization.")
    return cleaned


def normalize_iso_date(raw_date: str) -> str:
    """Validate and convert YYYYMMDD or YYYY-MM-DD into strict ISO YYYY-MM-DD."""
    compact = raw_date.strip()
    try:
        if len(compact) == 8 and compact.isdigit():
            parsed = dt.date(
                int(compact[0:4]),
                int(compact[4:6]),
                int(compact[6:8]),
            )
            return parsed.isoformat()
        if len(compact) == 10 and compact[4] == "-" and compact[7] == "-":
            parsed = dt.date.fromisoformat(compact)
            return parsed.isoformat()
    except ValueError as exc:
        raise EpisodeParseError(f"Invalid calendar date '{raw_date}': {exc}") from exc

    raise EpisodeParseError(
        f"Unsupported date format '{raw_date}'. Expected YYYYMMDD or YYYY-MM-DD."
    )


def strip_bom_and_normalize_newlines(raw_text: str) -> str:
    """Remove UTF-8 BOM if present and normalize CRLF/CR line endings to LF."""
    cleaned = raw_text.lstrip("\ufeff")
    return cleaned.replace("\r\n", "\n").replace("\r", "\n")


class BaseParser(ABC):
    """Abstract base class for pluggable transcript format parsers."""

    @abstractmethod
    def can_parse(self, file_path: Path, raw_text: str) -> bool:
        """Return True if this parser recognizes the transcript format."""

    @abstractmethod
    def parse(self, file_path: Path, raw_text: str, source: str) -> ParsedEpisode:
        """Extract normalized metadata and clean body text from raw_text."""
