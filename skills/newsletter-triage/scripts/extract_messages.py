#!/usr/bin/env python3
"""Deterministic parser for AgentMail MCP spillover JSON files.

When AgentMail MCP tools return full newsletter messages containing large HTML
bodies, Hermes Agent spills the raw JSON response to local cache files (for
example, ``/opt/data/cache/spillover/call_*.txt``). This stdlib-only CLI tool
unwraps those JSON payloads, extracts message metadata and clean readable body
text (falling back to HTML-to-text extraction when plain text is absent), and
prints a compact, deterministic representation for the LLM to summarize.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from typing import Final, Literal, TypedDict


# Output format choices supported by the CLI.
OutputFormat = Literal["text", "json"]

# Separator line printed between messages in human/LLM-readable text output.
MESSAGE_SEPARATOR: Final[str] = "=" * 80

# HTML tags whose inner content should be ignored completely when converting HTML to text.
IGNORED_HTML_TAGS: Final[frozenset[str]] = frozenset(
    {"script", "style", "head", "noscript", "template", "svg"}
)

# Invisible Unicode spacer/formatting characters often used as Mailchimp email preheader padding.
INVISIBLE_SPACERS_RE: Final[re.Pattern[str]] = re.compile(
    r"[\u034f\u200b\u200c\u200d\u2007\u2060\ufeff\u00ad]+"
)

# Anchor text patterns identifying a newsletter's "view in browser" / web version link.
WEB_VERSION_LABEL_RE: Final[re.Pattern[str]] = re.compile(
    r"\b("
    r"view(?:\s+this)?(?:\s+email)?\s+in\s+(?:your\s+)?browser|"
    r"view\s+online|"
    r"read\s+online|"
    r"read\s+(?:in\s+(?:your\s+)?browser|on\s+the\s+web)|"
    r"open\s+in\s+(?:your\s+)?browser|"
    r"web\s+version|"
    r"vedi(?:\s+questa)?(?:\s+email)?\s+nel\s+browser|"
    r"visualizza(?:\s+questa)?(?:\s+email)?\s+(?:nel\s+browser|online)|"
    r"leggi(?:\s+questa)?(?:\s+email)?\s+(?:nel\s+browser|online)|"
    r"apri\s+nel\s+browser|"
    r"versione\s+(?:web|online)"
    r")\b",
    re.IGNORECASE,
)

# URL patterns uniquely identifying provider web-version pages (e.g., MailUp /f/rnl.aspx)
# even when the anchor text is generic (such as "clicca qui").
WEB_VERSION_URL_RE: Final[re.Pattern[str]] = re.compile(
    r"(/f/rnl\.aspx\b|://mailchi\.mp/|campaign-archive\.com/\?u=)",
    re.IGNORECASE,
)

# Block-level HTML tags that should introduce line breaks during HTML-to-text conversion.
BLOCK_HTML_TAGS: Final[frozenset[str]] = frozenset(
    {
        "p",
        "div",
        "br",
        "hr",
        "li",
        "ul",
        "ol",
        "tr",
        "td",
        "th",
        "table",
        "section",
        "article",
        "header",
        "footer",
        "blockquote",
        "pre",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
    }
)


class ExtractedLink(TypedDict):
    """Normalized representation of a hyperlink extracted from a message."""

    text: str
    url: str


class ExtractedMessage(TypedDict):
    """Normalized representation of a single extracted AgentMail message."""

    source_file: str
    message_id: str
    thread_id: str
    subject: str
    sender: str
    timestamp: str
    web_version_url: str
    body_source: str
    text_length: int
    truncated: bool
    text: str
    links: list[ExtractedLink]


class CliArgs(argparse.Namespace):
    """Typed argparse namespace for CLI options."""

    file: list[str]
    output_format: OutputFormat
    max_chars: int
    include_links: bool


class _HtmlTextExtractor(HTMLParser):
    """Minimal stdlib HTML-to-text converter used only when plain text is missing."""

    def __init__(self) -> None:
        # Enable automatic conversion of HTML character references (e.g., &amp; -> &).
        super().__init__(convert_charrefs=True)
        # Track nesting depth inside ignored tags like <style> or <script>.
        self._ignore_depth: int = 0
        # Collect text chunks before normalizing whitespace.
        self._chunks: list[str] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        # Normalize tag name to lowercase for reliable comparisons.
        lower_tag = tag.lower()
        if lower_tag in IGNORED_HTML_TAGS:
            self._ignore_depth += 1
            return
        if self._ignore_depth == 0 and lower_tag in BLOCK_HTML_TAGS:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        lower_tag = tag.lower()
        if lower_tag in IGNORED_HTML_TAGS:
            if self._ignore_depth > 0:
                self._ignore_depth -= 1
            return
        if self._ignore_depth == 0 and lower_tag in BLOCK_HTML_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        # Emit text only when not inside an ignored tag.
        if self._ignore_depth == 0 and data:
            self._chunks.append(data)

    def get_text(self) -> str:
        """Return extracted text with collapsed horizontal whitespace and blank lines."""
        raw_text = "".join(self._chunks)
        return _normalize_whitespace(raw_text)


def _normalize_whitespace(text: str) -> str:
    """Clean invisible spacers, carriage returns, trailing spaces, and extra blank lines."""
    # Remove Mailchimp-style zero-width/combining preheader spacers and non-breaking spaces.
    cleaned = INVISIBLE_SPACERS_RE.sub("", text).replace("\u00a0", " ")
    # Standardize line endings first.
    normalized = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    # Trim trailing whitespace on each line while preserving paragraph structure.
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in normalized.split("\n")]
    joined = "\n".join(lines)
    # Collapse 3 or more consecutive newlines down to a single blank line.
    return re.sub(r"\n{3,}", "\n\n", joined).strip()


class _HtmlLinkExtractor(HTMLParser):
    """Stdlib HTML parser that extracts HTTP(S) hyperlinks with their anchor text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        # Track active <a> tag state while collecting its visible text.
        self._current_href: str | None = None
        self._current_fallback_label: str = ""
        self._current_chunks: list[str] = []
        self._links: list[ExtractedLink] = []

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        lower_tag = tag.lower()
        attr_map = {k.lower(): (v or "").strip() for k, v in attrs}

        if lower_tag == "a":
            href = attr_map.get("href", "")
            # Keep only HTTP(S) URLs; skip mailto:, tel:, javascript:, and fragments.
            if href.lower().startswith(("http://", "https://")):
                self._current_href = href
                self._current_fallback_label = (
                    attr_map.get("aria-label") or attr_map.get("title") or ""
                )
                self._current_chunks = []
        elif lower_tag == "img" and self._current_href is not None:
            # Capture image alt text when a button is rendered as an image inside <a>.
            alt_text = attr_map.get("alt", "")
            if alt_text:
                self._current_chunks.append(alt_text)

    def handle_data(self, data: str) -> None:
        if self._current_href is not None and data:
            self._current_chunks.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._current_href is not None:
            label = re.sub(r"\s+", " ", " ".join(self._current_chunks)).strip()
            if not label:
                label = self._current_fallback_label
            self._links.append({"text": label, "url": self._current_href})
            self._current_href = None
            self._current_fallback_label = ""
            self._current_chunks = []

    def get_links(self) -> list[ExtractedLink]:
        """Return deduplicated hyperlinks, merging distinct anchor labels per URL.

        Merging labels (e.g., ``Headline | Scopri di più``) prevents a button
        label from disappearing when an earlier headline link points to the same
        article URL.
        """
        seen_urls: dict[str, int] = {}
        labels_by_index: list[list[str]] = []
        deduped: list[ExtractedLink] = []

        for link in self._links:
            url = link["url"]
            label = link["text"]
            if url in seen_urls:
                idx = seen_urls[url]
                if label and label.casefold() not in {
                    existing.casefold() for existing in labels_by_index[idx]
                }:
                    labels_by_index[idx].append(label)
                    deduped[idx] = {
                        "text": " | ".join(labels_by_index[idx]),
                        "url": url,
                    }
            else:
                seen_urls[url] = len(deduped)
                labels_by_index.append([label] if label else [])
                deduped.append(link)

        return deduped


def extract_links_from_html(raw_html: str) -> list[ExtractedLink]:
    """Extract deduplicated HTTP(S) links and anchor labels from raw HTML."""
    extractor = _HtmlLinkExtractor()
    try:
        extractor.feed(raw_html)
        extractor.close()
    except Exception as exc:
        # Fail safely by warning on stderr and falling back to regex URL scanning.
        print(
            f"Warning: HTML link extraction encountered an issue ({exc}); using regex fallback.",
            file=sys.stderr,
        )
        urls = re.findall(r"https?://[^\s\"'<>]+", raw_html)
        seen: set[str] = set()
        fallback_links: list[ExtractedLink] = []
        for url in urls:
            if url not in seen:
                seen.add(url)
                fallback_links.append({"text": "", "url": url})
        return fallback_links
    return extractor.get_links()


def _find_web_version_url(links: Sequence[ExtractedLink]) -> str:
    """Identify the first link denoting a web/browser version by anchor label or URL pattern."""
    # Prefer explicit anchor labels first.
    for link in links:
        if link["text"] and WEB_VERSION_LABEL_RE.search(link["text"]):
            return link["url"]
    # Fall back to well-known provider web-version URL patterns (e.g., MailUp /f/rnl.aspx).
    for link in links:
        if WEB_VERSION_URL_RE.search(link["url"]):
            return link["url"]
    return ""


def _extract_links(data: dict[str, object]) -> list[ExtractedLink]:
    """Extract links preferring HTML fields (for buttons/anchors), with plain-text fallback."""
    for key in ("extractedHtml", "extracted_html", "html"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            links = extract_links_from_html(value)
            if links:
                return links

    # Fall back to scanning URLs in plain-text fields when no HTML payload exists.
    for key in ("extractedText", "extracted_text", "text", "body"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            urls = re.findall(r"https?://[^\s\"'<>)\]]+", value)
            seen: set[str] = set()
            text_links: list[ExtractedLink] = []
            for url in urls:
                cleaned = url.rstrip(".,;:")
                if cleaned not in seen:
                    seen.add(cleaned)
                    text_links.append({"text": "", "url": cleaned})
            if text_links:
                return text_links

    return []


def html_to_text(raw_html: str) -> str:
    """Convert raw HTML into clean plain text using the Python standard library."""
    extractor = _HtmlTextExtractor()
    try:
        extractor.feed(raw_html)
        extractor.close()
    except Exception as exc:
        # Fail safely by reporting to stderr and returning stripped text fallback.
        print(
            f"Warning: HTML parsing encountered an issue ({exc}); using raw text fallback.",
            file=sys.stderr,
        )
        return _normalize_whitespace(re.sub(r"<[^>]+>", " ", raw_html))
    return extractor.get_text()


def _as_dict(value: object) -> dict[str, object] | None:
    """Narrow an arbitrary JSON object to a string-keyed dictionary when possible."""
    if not isinstance(value, dict):
        return None
    return {str(key): item for key, item in value.items()}


def _try_parse_json(raw: str) -> object | None:
    """Attempt to decode a JSON string, returning None if it is not valid JSON."""
    stripped = raw.strip()
    if not stripped:
        return None
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return None


def _unwrap_payload(payload: object) -> list[dict[str, object]]:
    """Unwrap AgentMail/MCP response envelopes into a list of message dictionaries.

    Handles:
    - Direct message object: ``{"subject": ..., "from": ...}``
    - Stringified MCP wrapper: ``{"result": "{\"subject\": ...}"}``
    - Dict MCP wrapper: ``{"result": {"subject": ...}}`` or ``{"message": {...}}``
    - Standard MCP content blocks: ``{"content": [{"type": "text", "text": "{...}"}]}``
    - Batched lists: ``[{"subject": ...}, ...]`` or ``{"messages": [...]}``
    """
    # Unwrap stringified JSON directly if needed.
    if isinstance(payload, str):
        parsed = _try_parse_json(payload)
        if parsed is not None:
            return _unwrap_payload(parsed)
        return []

    # Unwrap lists of messages or content entries recursively.
    if isinstance(payload, list):
        messages: list[dict[str, object]] = []
        for item in payload:
            messages.extend(_unwrap_payload(item))
        return messages

    obj = _as_dict(payload)
    if obj is None:
        return []

    # Check common MCP wrapper keys ("result", "content", "messages", "message", "data").
    if "result" in obj:
        unwrapped = _unwrap_payload(obj["result"])
        if unwrapped:
            return unwrapped

    if "content" in obj and isinstance(obj["content"], list):
        content_messages: list[dict[str, object]] = []
        for block in obj["content"]:
            block_dict = _as_dict(block)
            if block_dict is None:
                continue
            block_text = block_dict.get("text")
            if isinstance(block_text, str):
                content_messages.extend(_unwrap_payload(block_text))
        if content_messages:
            return content_messages

    if "messages" in obj and isinstance(obj["messages"], list):
        return _unwrap_payload(obj["messages"])

    if "message" in obj:
        unwrapped_single = _unwrap_payload(obj["message"])
        if unwrapped_single:
            return unwrapped_single

    if "data" in obj and not any(
        key in obj for key in ("subject", "from", "text", "extractedText", "html")
    ):
        unwrapped_data = _unwrap_payload(obj["data"])
        if unwrapped_data:
            return unwrapped_data

    # Treat this dictionary itself as a message payload.
    return [obj]


def _get_first_str(data: dict[str, object], keys: Sequence[str]) -> str:
    """Return the first non-empty string value found across candidate keys."""
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _format_sender(raw_sender: object) -> str:
    """Normalize sender metadata whether stored as a string, dict, or list."""
    if isinstance(raw_sender, str):
        return raw_sender.strip()

    sender_dict = _as_dict(raw_sender)
    if sender_dict is not None:
        name = _get_first_str(sender_dict, ("name", "displayName", "display_name"))
        email = _get_first_str(sender_dict, ("email", "address"))
        if name and email:
            return f"{name} <{email}>"
        return name or email

    if isinstance(raw_sender, list):
        formatted = [_format_sender(item) for item in raw_sender]
        return ", ".join(entry for entry in formatted if entry)

    return ""


def _extract_body(data: dict[str, object]) -> tuple[str, str]:
    """Extract readable body text and record which payload field supplied it."""
    # Prefer AgentMail's cleaned plain-text fields first to avoid HTML noise.
    for key in ("extractedText", "extracted_text", "text", "body"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return _normalize_whitespace(value), key

    # Fall back to stripping tags from HTML fields when no plain text exists.
    for key in ("extractedHtml", "extracted_html", "html"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return html_to_text(value), f"{key} (stripped)"

    # Fall back to preview/snippet only as a last resort.
    for key in ("preview", "snippet"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return _normalize_whitespace(value), key

    return "", "empty"


def extract_from_file(
    file_path: Path, max_chars: int, include_links: bool = False
) -> list[ExtractedMessage]:
    """Read a spillover file and extract all normalized messages contained in it."""
    try:
        raw_content = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(f"Cannot read file '{file_path}': {exc}") from exc

    parsed = _try_parse_json(raw_content)
    if parsed is None:
        raise ValueError(f"File '{file_path}' does not contain valid JSON.")

    raw_messages = _unwrap_payload(parsed)
    if not raw_messages:
        raise ValueError(f"No message object found inside '{file_path}'.")

    extracted: list[ExtractedMessage] = []
    for msg in raw_messages:
        body_text, body_source = _extract_body(msg)
        original_length = len(body_text)
        truncated = False

        # Apply optional character cap only when explicitly requested (> 0).
        if max_chars > 0 and original_length > max_chars:
            body_text = body_text[:max_chars].rstrip() + "\n[...TRUNCATED...]"
            truncated = True

        sender = _format_sender(msg.get("from"))
        if not sender:
            sender = _format_sender(msg.get("from_"))
        if not sender:
            sender = _format_sender(msg.get("sender"))

        # Always scan links to detect a web-version URL; keep full list only when requested.
        all_links = _extract_links(msg)
        web_version_url = _find_web_version_url(all_links)
        links = all_links if include_links else []

        extracted.append(
            {
                "source_file": str(file_path),
                "message_id": _get_first_str(msg, ("message_id", "messageId", "id")),
                "thread_id": _get_first_str(msg, ("thread_id", "threadId")),
                "subject": _get_first_str(msg, ("subject", "title")),
                "sender": sender,
                "timestamp": _get_first_str(
                    msg,
                    (
                        "timestamp",
                        "received_at",
                        "receivedAt",
                        "created_at",
                        "createdAt",
                        "date",
                    ),
                ),
                "web_version_url": web_version_url,
                "body_source": body_source,
                "text_length": original_length,
                "truncated": truncated,
                "text": body_text,
                "links": links,
            }
        )

    return extracted


def format_text_output(
    messages: Sequence[ExtractedMessage], include_links: bool = False
) -> str:
    """Render extracted messages into a clean plain-text block for LLM analysis."""
    blocks: list[str] = []
    for index, msg in enumerate(messages, start=1):
        lines = [
            MESSAGE_SEPARATOR,
            f"MESSAGE #{index}",
            f"SOURCE_FILE: {msg['source_file']}",
            f"MESSAGE_ID: {msg['message_id'] or 'N/A'}",
            f"THREAD_ID: {msg['thread_id'] or 'N/A'}",
            f"SUBJECT: {msg['subject'] or 'N/A'}",
            f"FROM: {msg['sender'] or 'N/A'}",
            f"TIMESTAMP: {msg['timestamp'] or 'N/A'}",
            f"WEB_VERSION_URL: {msg['web_version_url'] or 'N/A'}",
            f"BODY_SOURCE: {msg['body_source']}",
            f"TEXT_LENGTH: {msg['text_length']}",
            f"TRUNCATED: {'yes' if msg['truncated'] else 'no'}",
            "--- BODY ---",
            msg["text"] if msg["text"] else "[EMPTY BODY]",
        ]
        if include_links:
            lines.append("--- LINKS ---")
            if msg["links"]:
                for link in msg["links"]:
                    if link["text"]:
                        lines.append(f"- [{link['text']}] <{link['url']}>")
                    else:
                        lines.append(f"- <{link['url']}>")
            else:
                lines.append("[NO LINKS FOUND]")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser with explicit named flags."""
    parser = argparse.ArgumentParser(
        description=(
            "Extract metadata and clean plain-text bodies from AgentMail MCP "
            "spillover JSON files."
        )
    )
    parser.add_argument(
        "--file",
        action="append",
        required=True,
        help="Path to an AgentMail MCP spillover JSON file (repeatable).",
    )
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=["text", "json"],
        default="text",
        help="Output format: 'text' (default) for LLM reading or 'json'.",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=0,
        help=(
            "Optional maximum character count per message body (0 = no limit, "
            "default: 0)."
        ),
    )
    parser.add_argument(
        "--include-links",
        action="store_true",
        default=False,
        help=(
            "Also extract anchor text and URLs from HTML/text (useful for "
            "newsletter-specific rules that require opening button links)."
        ),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning an explicit shell exit status."""
    parser = build_parser()
    args = parser.parse_args(argv, namespace=CliArgs())

    if args.max_chars < 0:
        print("Error: --max-chars must be 0 or a positive integer.", file=sys.stderr)
        return 1

    all_messages: list[ExtractedMessage] = []
    errors: list[str] = []

    # Process every requested spillover file, collecting errors without losing valid files.
    for raw_path in args.file:
        path = Path(raw_path)
        try:
            all_messages.extend(
                extract_from_file(
                    path,
                    max_chars=args.max_chars,
                    include_links=args.include_links,
                )
            )
        except (RuntimeError, ValueError) as exc:
            errors.append(str(exc))

    # Report any file-level errors clearly to stderr.
    for error_message in errors:
        print(f"Error: {error_message}", file=sys.stderr)

    # Emit extracted messages to stdout if at least one succeeded.
    if all_messages:
        if args.output_format == "json":
            print(json.dumps(all_messages, indent=2, ensure_ascii=False))
        else:
            print(format_text_output(all_messages, include_links=args.include_links))

    # Return non-zero if any input file failed to parse.
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
