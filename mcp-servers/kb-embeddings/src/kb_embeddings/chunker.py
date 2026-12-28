"""Sentence-aware text chunker designed for Italian spoken transcripts.

Many podcast transcripts arrive as a single continuous paragraph with no blank
lines. This chunker splits reliably on sentence boundaries ('. ', '? ', '! ',
or paragraph breaks), preserves exact character offsets in the source text,
never drops text, and applies a ~15-20% sentence-aligned overlap between
consecutive chunks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TextChunk:
    """A single contiguous chunk extracted from an episode transcript."""

    chunk_index: int
    text: str
    char_start: int
    char_end: int


@dataclass(frozen=True)
class _Span:
    """Internal helper storing an atomic text unit and its offsets."""

    start: int
    end: int
    text: str


# Matches sentence-ending punctuation followed by whitespace (including newlines),
# while avoiding splits after single-letter abbreviations or inside URLs/decimals
# because URLs/decimals do not have whitespace immediately after '.'.
_SENTENCE_BREAK_RE = re.compile(r"(?<=[.!?…])\s+|\n{2,}")


def _split_long_span(text: str, start: int, end: int, max_chars: int) -> list[_Span]:
    """Split an overly long sentence on whitespace boundaries without losing chars."""
    spans: list[_Span] = []
    cursor = start

    while cursor < end:
        # Skip leading whitespace for the new sub-span.
        while cursor < end and text[cursor].isspace():
            cursor += 1
        if cursor >= end:
            break

        limit = min(cursor + max_chars, end)
        if limit == end:
            sub = text[cursor:end].rstrip()
            if sub:
                spans.append(_Span(cursor, cursor + len(sub), sub))
            break

        # Walk backward from limit to find the nearest whitespace boundary.
        split_at = text.rfind(" ", cursor, limit)
        if split_at <= cursor:
            # No space found (e.g. a very long token); hard-cut at limit.
            split_at = limit

        sub = text[cursor:split_at].rstrip()
        if sub:
            spans.append(_Span(cursor, cursor + len(sub), sub))
        cursor = split_at

    return spans


def _extract_sentence_spans(text: str, max_chars: int) -> list[_Span]:
    """Break text into sentence-level spans with exact character offsets."""
    spans: list[_Span] = []
    cursor = 0
    length = len(text)

    for match in _SENTENCE_BREAK_RE.finditer(text):
        seg_end = match.start()
        # Trim leading/trailing whitespace within the slice while keeping exact offsets.
        seg_start = cursor
        while seg_start < seg_end and text[seg_start].isspace():
            seg_start += 1
        while seg_end > seg_start and text[seg_end - 1].isspace():
            seg_end -= 1

        if seg_end > seg_start:
            if seg_end - seg_start > max_chars:
                spans.extend(_split_long_span(text, seg_start, seg_end, max_chars))
            else:
                spans.append(_Span(seg_start, seg_end, text[seg_start:seg_end]))
        cursor = match.end()

    # Handle remaining trailing text after the last delimiter.
    seg_start = cursor
    seg_end = length
    while seg_start < seg_end and text[seg_start].isspace():
        seg_start += 1
    while seg_end > seg_start and text[seg_end - 1].isspace():
        seg_end -= 1

    if seg_end > seg_start:
        if seg_end - seg_start > max_chars:
            spans.extend(_split_long_span(text, seg_start, seg_end, max_chars))
        else:
            spans.append(_Span(seg_start, seg_end, text[seg_start:seg_end]))

    return spans


def chunk_text(
    text: str,
    *,
    target_chars: int = 1400,
    max_chars: int = 1600,
    overlap_chars: int = 240,
) -> list[TextChunk]:
    """Split a transcript into overlapping, sentence-aligned TextChunk items.

    Args:
        text: Cleaned transcript body text.
        target_chars: Preferred chunk length (sized safely for 512-token E5 models
            including the contextual header).
        max_chars: Upper bound before forcing a split.
        overlap_chars: Target overlap in characters between consecutive chunks
            (~15-20% of target_chars).

    Returns:
        Ordered list of TextChunk objects covering the entire input text.
    """
    if target_chars <= 0:
        raise ValueError("target_chars must be positive.")
    if max_chars < target_chars:
        raise ValueError("max_chars must be greater than or equal to target_chars.")
    if overlap_chars < 0 or overlap_chars >= target_chars:
        raise ValueError("overlap_chars must be in [0, target_chars).")

    if not text.strip():
        return []

    spans = _extract_sentence_spans(text, max_chars=max_chars)
    if not spans:
        return []

    chunks: list[TextChunk] = []
    start_idx = 0
    total_spans = len(spans)

    while start_idx < total_spans:
        end_idx = start_idx
        chunk_start = spans[start_idx].start

        # Greedily add whole sentences until we reach target_chars (or max_chars).
        while end_idx < total_spans:
            candidate_len = spans[end_idx].end - chunk_start
            if end_idx > start_idx and candidate_len > target_chars:
                # Allow one extra sentence only if it still fits within max_chars
                # and the current chunk is still noticeably short (< 70% target).
                current_len = spans[end_idx - 1].end - chunk_start
                if current_len < int(target_chars * 0.7) and candidate_len <= max_chars:
                    end_idx += 1
                break
            end_idx += 1

        # Always advance at least one span to guarantee termination.
        if end_idx == start_idx:
            end_idx = start_idx + 1

        chunk_end = spans[end_idx - 1].end
        chunk_slice = text[chunk_start:chunk_end]
        chunks.append(
            TextChunk(
                chunk_index=len(chunks),
                text=chunk_slice,
                char_start=chunk_start,
                char_end=chunk_end,
            )
        )

        # If we reached the end of all spans, we are done.
        if end_idx >= total_spans:
            break

        # Compute next start_idx by walking backward to cover ~overlap_chars.
        if overlap_chars == 0:
            next_start = end_idx
        else:
            next_start = end_idx
            while next_start > start_idx + 1:
                candidate_overlap = chunk_end - spans[next_start - 1].start
                if candidate_overlap > overlap_chars and next_start < end_idx:
                    break
                next_start -= 1

            # Guarantee forward progress even if a single span exceeds overlap_chars.
            if next_start <= start_idx:
                next_start = start_idx + 1

        start_idx = next_start

    return chunks
