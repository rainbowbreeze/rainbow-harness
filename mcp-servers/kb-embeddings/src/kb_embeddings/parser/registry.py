"""Extensible parser registry for transcript ingestion."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from kb_embeddings.parser.base import BaseParser, EpisodeParseError, ParsedEpisode
from kb_embeddings.parser.generic import GenericHeaderParser
from kb_embeddings.parser.star_bracket import StarBracketDateParser


class ParserRegistry:
    """Dispatches transcript files to the first matching BaseParser."""

    def __init__(self, parsers: Sequence[BaseParser] | None = None) -> None:
        if parsers is not None:
            self._parsers: list[BaseParser] = list(parsers)
        else:
            # Ordered from most specific format to most general fallback.
            self._parsers = [
                StarBracketDateParser(),
                GenericHeaderParser(),
            ]

    def register(self, parser: BaseParser, *, prepend: bool = True) -> None:
        """Register an additional parser (prepended by default for priority)."""
        if prepend:
            self._parsers.insert(0, parser)
        else:
            self._parsers.append(parser)

    def parse_text(self, file_path: Path, raw_text: str, source: str) -> ParsedEpisode:
        """Parse already-loaded transcript text using the first matching parser."""
        if not source.strip():
            raise EpisodeParseError("Source slug must be a non-empty string.")

        for parser in self._parsers:
            if parser.can_parse(file_path, raw_text):
                return parser.parse(file_path, raw_text, source)

        raise EpisodeParseError(
            f"No registered parser matched file '{file_path}'. "
            "Verify the header format or register a custom parser."
        )

    def parse_file(self, file_path: Path, source: str) -> ParsedEpisode:
        """Read a UTF-8 transcript file from disk and parse it."""
        try:
            raw_text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise EpisodeParseError(f"Failed to read '{file_path}': {exc}") from exc
        return self.parse_text(file_path, raw_text, source)
