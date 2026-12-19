#!/usr/bin/env python3
"""Deterministic CLI for managing a multi-store personal shopping list and product catalog.

Zero external dependencies (Python 3.10+ standard library only).
All data files live inside ${BRAIN_SHOPPINGLIST_PATH} (or --data-dir):
  - config.json    : stores, aisle ordering, currency settings
  - catalogo.json  : learned product preferences, aliases, variants, prices, online URLs
  - lista.json     : active shopping list (source of truth)
  - lista.md       : auto-generated human-readable Markdown checklist (grouped by store & aisle)
  - history.jsonl  : append-only JSONL archive of completed shopping trips
  - storico.md     : auto-generated reverse-chronological Markdown trip history
"""

from __future__ import annotations

import argparse
import difflib
import json
import math
import os
import re
import sys
import tempfile
import unicodedata
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Final, Literal, TypedDict, cast
from urllib.parse import urlparse


AskMode = Literal["auto", "variant", "always-ask"]
LookupStatus = Literal["exact", "ambiguous", "not_found"]
JsonPayload = dict[str, object]


class UrlEntry(TypedDict):
    label: str
    url: str


class ConfigData(TypedDict):
    default_store: str
    currency: str
    currency_symbol: str
    stores: list[str]
    aisles: list[str]


class CatalogItem(TypedDict):
    id: str
    name: str
    aliases: list[str]
    ask_mode: AskMode
    brand: str | None
    size: str | None
    default_qty: int | float
    unit: str
    aisle: str
    store: str
    price: float | None
    price_unit: str
    urls: list[UrlEntry]
    variants: list[str]
    notes: str
    times_bought: int
    last_bought: str | None
    created_at: str
    updated_at: str


class CatalogData(TypedDict):
    version: int
    updated_at: str
    items: dict[str, CatalogItem]


class ActiveEntry(TypedDict):
    entry_id: str
    catalog_id: str | None
    name: str
    variant: str | None
    brand: str | None
    size: str | None
    qty: int | float
    unit: str
    aisle: str
    store: str
    price: float | None
    price_unit: str
    urls: list[UrlEntry]
    notes: str
    one_off: bool
    override: bool
    checked: bool
    added_at: str


class ActiveListData(TypedDict):
    version: int
    updated_at: str
    items: list[ActiveEntry]


class LookupCandidate(CatalogItem, total=False):
    in_active_list: bool
    active_entries: list[ActiveEntry]


class LookupResult(TypedDict):
    query: str
    status: LookupStatus
    match_type: str | None
    score: float | None
    match: LookupCandidate | None
    candidates: list[LookupCandidate]


class TotalsData(TypedDict):
    estimated_total: float | None
    priced_count: int
    unpriced_count: int


class TripRecord(TypedDict):
    date: str
    stores: list[str]
    purchased_count: int
    purchased: list[ActiveEntry]
    kept_in_scope: list[ActiveEntry]
    estimated_total: float | None
    unpriced_count: int
    notes: str


class CLIArgs(argparse.Namespace):
    def __init__(self) -> None:
        super().__init__()
        self.data_dir: str | None = None
        self.json: bool = False
        self.command: str = ""
        self.handler: Callable[[ShoppingStore, CLIArgs], JsonPayload] | None = None

        # lookup
        self.queries: list[str] = []

        # common item / fields
        self.item: str | None = None
        self.items: list[str] = []
        self.id: str | None = None
        self.name: str | None = None
        self.aliases: list[str] = []
        self.add_aliases: list[str] = []
        self.remove_aliases: list[str] = []
        self.ask_mode: str | None = None
        self.brand: str | None = None
        self.size: str | None = None
        self.qty: str | None = None
        self.add_qty: str | None = None
        self.unit: str | None = None
        self.aisle: str | None = None
        self.aisles: list[str] = []
        self.store: str | None = None
        self.stores: list[str] = []
        self.filter_store: str | None = None
        self.price: str | None = None
        self.price_unit: str | None = None
        self.urls: list[str] = []
        self.replace_urls: bool = False
        self.remove_urls: list[str] = []
        self.targets: list[str] = []
        self.variants: list[str] = []
        self.add_variants: list[str] = []
        self.remove_variants: list[str] = []
        self.variant: str | None = None
        self.notes: str | None = None
        self.search: str | None = None

        # behavior flags
        self.sync_active: bool = False
        self.sync_catalog: bool = False
        self.one_off: bool = False
        self.override: bool = False
        self.increment: bool = False
        self.set_qty: bool = False
        self.all_matches: bool = False
        self.unchecked_only: bool = False
        self.chat: bool = False
        self.except_items: list[str] = []
        self.checked_only: bool = False
        self.date: str | None = None
        self.limit: int = 10


DEFAULT_CONFIG: Final[ConfigData] = {
    "default_store": "Supermercato",
    "currency": "EUR",
    "currency_symbol": "€",
    "stores": [
        "Supermercato",
        "Mercato",
        "Farmacia",
        "Ferramenta",
        "Online",
    ],
    "aisles": [
        "Ortofrutta",
        "Panetteria",
        "Carne & Pesce",
        "Latticini & Frigo",
        "Surgelati",
        "Dispensa",
        "Bevande",
        "Casa & Igiene",
        "Altro",
    ],
}

VALID_ASK_MODES: Final[tuple[AskMode, ...]] = ("auto", "variant", "always-ask")

KNOWN_URL_LABELS: Final[dict[str, str]] = {
    "esselungaacasa.it": "Esselunga",
    "esselunga.it": "Esselunga",
    "amazon.it": "Amazon",
    "amazon.com": "Amazon",
    "carrefour.it": "Carrefour",
    "easycoop.com": "Coop",
    "coopshop.it": "Coop",
    "coop.it": "Coop",
    "spesaonline.conad.it": "Conad",
    "conad.it": "Conad",
    "lidl.it": "Lidl",
    "cortilia.it": "Cortilia",
    "everli.com": "Everli",
    "pamacasa.pampanorama.it": "Pam",
    "iperalspesaonline.it": "Iperal",
    "tigros.it": "Tigros",
    "bennet.com": "Bennet",
    "eurospin.it": "Eurospin",
    "decathlon.it": "Decathlon",
    "ikea.com": "IKEA",
}

INDIFFERENT_BRANDS: Final[frozenset[str]] = frozenset({"indifferente", "qualsiasi", "any", "none", "null", "-"})


class ShoppingError(Exception):
    """Domain or input error returned cleanly to stderr and optional JSON stdout."""

    def __init__(self, message: str, code: str = "error", details: JsonPayload | None = None) -> None:
        super().__init__(message)
        self.message: str = message
        self.code: str = code
        self.details: JsonPayload = details or {}


# ---------------------------------------------------------------------------
# Normalization, Italian matching, formatting, and validation helpers
# ---------------------------------------------------------------------------


def today_iso() -> str:
    return date.today().isoformat()


def normalize_text(text: str | None) -> str:
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", text.strip().lower())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", stripped)
    return re.sub(r"\s+", " ", cleaned).strip()


def slugify(text: str) -> str:
    norm = normalize_text(text)
    slug = norm.replace(" ", "-")
    slug = re.sub(r"-+", "-", slug).strip("-")
    if not slug:
        raise ShoppingError(f"Cannot derive a valid slug from '{text}'.", code="invalid_slug")
    return slug


def _italian_word_variants(word: str) -> set[str]:
    variants: set[str] = {word}
    if len(word) < 4:
        return variants
    if word.endswith("chi") and len(word) >= 5:
        variants.add(word[:-3] + "co")
    if word.endswith("che") and len(word) >= 5:
        variants.add(word[:-3] + "ca")
    if word.endswith("ghi") and len(word) >= 5:
        variants.add(word[:-3] + "go")
    if word.endswith("ghe") and len(word) >= 5:
        variants.add(word[:-3] + "ga")
    if word.endswith("co") and len(word) >= 4:
        variants.add(word[:-2] + "chi")
    if word.endswith("ca") and len(word) >= 4:
        variants.add(word[:-2] + "che")
    if word.endswith("go") and len(word) >= 4:
        variants.add(word[:-2] + "ghi")
    if word.endswith("ga") and len(word) >= 4:
        variants.add(word[:-2] + "ghe")
    if word.endswith("io") and len(word) >= 4:
        variants.add(word[:-1])
    if word.endswith("a"):
        variants.add(word[:-1] + "e")
    elif word.endswith("e"):
        variants.add(word[:-1] + "a")
        variants.add(word[:-1] + "i")
    elif word.endswith("o"):
        variants.add(word[:-1] + "i")
    elif word.endswith("i"):
        variants.add(word[:-1] + "o")
        variants.add(word[:-1] + "e")
        variants.add(word + "o")
    return variants


def italian_phrase_variants(text: str) -> set[str]:
    norm = normalize_text(text)
    if not norm:
        return set()
    tokens = norm.split()
    if len(tokens) == 1:
        return _italian_word_variants(tokens[0])
    first_vars = _italian_word_variants(tokens[0])
    last_vars = _italian_word_variants(tokens[-1])
    middle = tokens[1:-1]
    result: set[str] = {norm}
    for fv in first_vars:
        result.add(" ".join([fv, *middle, tokens[-1]]))
    for lv in last_vars:
        result.add(" ".join([tokens[0], *middle, lv]))
    for fv in first_vars:
        for lv in last_vars:
            result.add(" ".join([fv, *middle, lv]))
    return result


def parse_number(value: str | int | float | None, *, field_name: str, allow_zero: bool = False) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
    else:
        raw = value.strip()
        if not raw or raw.lower() in {"none", "null", "clear", "-"}:
            return None
        raw = raw.replace("€", "").replace("EUR", "").replace("eur", "").strip()
        if "," in raw and "." in raw:
            if raw.rfind(",") > raw.rfind("."):
                raw = raw.replace(".", "").replace(",", ".")
            else:
                raw = raw.replace(",", "")
        elif "," in raw:
            raw = raw.replace(",", ".")
        try:
            num = float(raw)
        except ValueError as exc:
            raise ShoppingError(f"Invalid {field_name}: '{value}'.", code="invalid_number") from exc

    if not math.isfinite(num):
        raise ShoppingError(f"Invalid {field_name}: '{value}' must be a finite number.", code="invalid_number")

    if allow_zero:
        if num < 0:
            raise ShoppingError(f"{field_name} cannot be negative: {num}.", code="invalid_number")
    else:
        if num <= 0:
            raise ShoppingError(f"{field_name} must be greater than zero: {num}.", code="invalid_number")
    return round(num, 4)


def parse_iso_date(value: str) -> str:
    raw = value.strip()
    try:
        return date.fromisoformat(raw).isoformat()
    except ValueError as exc:
        raise ShoppingError(f"Invalid date '{value}'. Expected ISO format YYYY-MM-DD.", code="invalid_date") from exc


def require_non_empty_str(value: str, *, field_name: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ShoppingError(f"--{field_name} cannot be empty.", code="invalid_argument")
    return cleaned


def parse_price(value: str | int | float | None) -> float | None:
    num = parse_number(value, field_name="price", allow_zero=True)
    return round(num, 2) if num is not None else None


def parse_qty(value: str | int | float | None) -> int | float:
    num = parse_number(value, field_name="quantity", allow_zero=False)
    if num is None:
        raise ShoppingError("Quantity cannot be empty.", code="invalid_number")
    if num == int(num):
        return int(num)
    return round(num, 3)


def parse_ask_mode(value: str) -> AskMode:
    if value == "auto":
        return "auto"
    if value == "variant":
        return "variant"
    if value == "always-ask":
        return "always-ask"
    raise ShoppingError(f"Invalid ask_mode '{value}'.", code="invalid_ask_mode")


def format_number_it(value: int | float) -> str:
    if float(value) == int(value):
        return str(int(value))
    text = f"{float(value):.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def format_eur(amount: float, symbol: str = "€") -> str:
    return f"{symbol}{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def format_qty(qty: int | float, unit: str | None) -> str:
    num_str = format_number_it(qty)
    u = (unit or "pz").strip()
    if normalize_text(u) in {"", "pz", "pezzo", "pezzi"}:
        return f"x{num_str}"
    return f"{num_str} {u}"


def derive_url_label(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host in KNOWN_URL_LABELS:
        return KNOWN_URL_LABELS[host]
    for domain, label in KNOWN_URL_LABELS.items():
        if host.endswith("." + domain):
            return label
    return host or "Link"


def parse_url_spec(spec: str) -> UrlEntry:
    raw = spec.strip()
    if not raw:
        raise ShoppingError("URL cannot be empty.", code="invalid_url")

    label: str | None = None
    url = raw
    if "=" in raw and not raw.lower().startswith(("http://", "https://")):
        left, right = raw.split("=", 1)
        if right.strip().lower().startswith(("http://", "https://")):
            label = left.strip()
            url = right.strip()

    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ShoppingError(
            f"Invalid URL '{spec}'. Must start with http:// or https:// (or 'Label=https://...').",
            code="invalid_url",
        )
    return {"label": label or derive_url_label(url), "url": url}


def clone_urls(entries: Sequence[UrlEntry]) -> list[UrlEntry]:
    return [{"label": entry["label"], "url": entry["url"]} for entry in entries]


def clone_active_entry(entry: ActiveEntry, *, checked: bool | None = None) -> ActiveEntry:
    return {
        "entry_id": entry["entry_id"],
        "catalog_id": entry["catalog_id"],
        "name": entry["name"],
        "variant": entry["variant"],
        "brand": entry["brand"],
        "size": entry["size"],
        "qty": entry["qty"],
        "unit": entry["unit"],
        "aisle": entry["aisle"],
        "store": entry["store"],
        "price": entry["price"],
        "price_unit": entry["price_unit"],
        "urls": clone_urls(entry["urls"]),
        "notes": entry["notes"],
        "one_off": entry["one_off"],
        "override": entry["override"],
        "checked": entry["checked"] if checked is None else checked,
        "added_at": entry["added_at"],
    }


def merge_urls(existing: Sequence[UrlEntry], additions: Sequence[str], *, replace: bool = False) -> list[UrlEntry]:
    result: list[UrlEntry] = [] if replace else clone_urls(existing)
    by_url: dict[str, int] = {entry["url"]: idx for idx, entry in enumerate(result)}
    for spec in additions:
        parsed = parse_url_spec(spec)
        if parsed["url"] in by_url:
            idx = by_url[parsed["url"]]
            if "=" in spec and not spec.strip().lower().startswith(("http://", "https://")):
                result[idx]["label"] = parsed["label"]
        else:
            by_url[parsed["url"]] = len(result)
            result.append(parsed)
    return result


def remove_url_entries(existing: Sequence[UrlEntry], targets: Sequence[str]) -> tuple[list[UrlEntry], int]:
    norm_targets = {t.strip().lower() for t in targets if t.strip()}
    kept: list[UrlEntry] = []
    removed = 0
    for entry in existing:
        if entry["url"].strip().lower() in norm_targets or entry["label"].strip().lower() in norm_targets:
            removed += 1
        else:
            kept.append({"label": entry["label"], "url": entry["url"]})
    return kept, removed


def clean_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped or stripped.lower() in {"none", "null", "clear"}:
        return None
    return stripped


def normalize_brand(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped or stripped.lower() in {"none", "null", "clear"}:
        return None
    if stripped.lower() in {"indifferente", "qualsiasi", "any"}:
        return "indifferente"
    return stripped


def compute_line_total(item: ActiveEntry) -> float | None:
    price = item["price"]
    if price is None:
        return None
    unit = normalize_text(item["unit"] or "pz") or "pz"
    price_unit = normalize_text(item["price_unit"] or item["unit"] or "pz") or "pz"
    if unit != price_unit:
        return None
    return round(float(price) * float(item["qty"]), 2)


def display_title_for_entry(entry: ActiveEntry) -> str:
    name = entry["name"]
    variant = entry["variant"]
    if variant and normalize_text(variant) not in normalize_text(name):
        return f"{name} — {variant}"
    return name


def clone_default_config() -> ConfigData:
    return {
        "default_store": DEFAULT_CONFIG["default_store"],
        "currency": DEFAULT_CONFIG["currency"],
        "currency_symbol": DEFAULT_CONFIG["currency_symbol"],
        "stores": list(DEFAULT_CONFIG["stores"]),
        "aisles": list(DEFAULT_CONFIG["aisles"]),
    }


# ---------------------------------------------------------------------------
# Atomic storage layer
# ---------------------------------------------------------------------------


def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: object) -> None:
    content = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    atomic_write_text(path, content)


def append_jsonl(path: Path, record: TripRecord) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def read_json_object(path: Path) -> dict[str, object]:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ShoppingError(f"Failed to read '{path}': {exc}", code="io_error") from exc
    try:
        parsed: object = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ShoppingError(f"Corrupted JSON in '{path}': {exc}", code="corrupted_data") from exc
    if not isinstance(parsed, dict):
        raise ShoppingError(
            f"Invalid JSON structure in '{path}': expected object, got {type(parsed).__name__}.",
            code="corrupted_data",
        )
    return cast(dict[str, object], parsed)


def resolve_data_dir(cli_data_dir: str | None) -> Path:
    raw = cli_data_dir or os.environ.get("BRAIN_SHOPPINGLIST_PATH")
    if not raw or not raw.strip():
        raise ShoppingError(
            "Data directory not configured. Set ${BRAIN_SHOPPINGLIST_PATH} or pass --data-dir <path>.",
            code="missing_data_dir",
        )
    return Path(raw).expanduser().resolve()


class ShoppingStore:
    """Manages all JSON and Markdown artifacts inside data_dir."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir: Path = data_dir
        self.config_path: Path = data_dir / "config.json"
        self.catalog_path: Path = data_dir / "catalogo.json"
        self.list_path: Path = data_dir / "lista.json"
        self.list_md_path: Path = data_dir / "lista.md"
        self.history_jsonl_path: Path = data_dir / "history.jsonl"
        self.history_md_path: Path = data_dir / "storico.md"

    def ensure_initialized(self) -> JsonPayload:
        created: list[str] = []
        self.data_dir.mkdir(parents=True, exist_ok=True)

        if not self.config_path.exists():
            atomic_write_json(self.config_path, clone_default_config())
            created.append("config.json")

        if not self.catalog_path.exists():
            empty_catalog: CatalogData = {"version": 1, "updated_at": today_iso(), "items": {}}
            atomic_write_json(self.catalog_path, empty_catalog)
            created.append("catalogo.json")

        if not self.list_path.exists():
            empty_list: ActiveListData = {"version": 1, "updated_at": today_iso(), "items": []}
            atomic_write_json(self.list_path, empty_list)
            created.append("lista.json")

        if not self.list_md_path.exists():
            config = self.load_config()
            active = self.load_list(sync_md=False)
            atomic_write_text(self.list_md_path, self.render_list_markdown(active, config))
            created.append("lista.md")

        if not self.history_md_path.exists():
            atomic_write_text(self.history_md_path, "# Storico della spesa\n\n_Nessuna spesa registrata._\n")
            created.append("storico.md")

        return {"data_dir": str(self.data_dir), "created": created}

    def load_config(self) -> ConfigData:
        merged = clone_default_config()
        if not self.config_path.exists():
            return merged
        raw = read_json_object(self.config_path)
        default_store = raw.get("default_store")
        if isinstance(default_store, str):
            merged["default_store"] = default_store
        currency = raw.get("currency")
        if isinstance(currency, str):
            merged["currency"] = currency
        currency_symbol = raw.get("currency_symbol")
        if isinstance(currency_symbol, str):
            merged["currency_symbol"] = currency_symbol
        stores = raw.get("stores")
        if isinstance(stores, list):
            merged["stores"] = [str(s) for s in cast(list[object], stores)]
        aisles = raw.get("aisles")
        if isinstance(aisles, list):
            merged["aisles"] = [str(a) for a in cast(list[object], aisles)]
        return merged

    def save_config(self, config: ConfigData) -> None:
        atomic_write_json(self.config_path, config)

    def load_catalog(self) -> CatalogData:
        if not self.catalog_path.exists():
            return {"version": 1, "updated_at": today_iso(), "items": {}}
        raw = read_json_object(self.catalog_path)
        if not isinstance(raw.get("items"), dict):
            raise ShoppingError(
                f"Invalid catalog format in '{self.catalog_path}': 'items' must be an object.",
                code="corrupted_data",
            )
        return cast(CatalogData, raw)

    def save_catalog(self, catalog: CatalogData) -> None:
        catalog["updated_at"] = today_iso()
        atomic_write_json(self.catalog_path, catalog)

    def load_list(self, *, sync_md: bool = True) -> ActiveListData:
        if not self.list_path.exists():
            active: ActiveListData = {"version": 1, "updated_at": today_iso(), "items": []}
        else:
            raw = read_json_object(self.list_path)
            if not isinstance(raw.get("items"), list):
                raise ShoppingError(
                    f"Invalid list format in '{self.list_path}': 'items' must be a list.",
                    code="corrupted_data",
                )
            active = cast(ActiveListData, raw)
        if sync_md:
            changed = self.sync_markdown_checkboxes(active)
            if changed:
                self.save_list(active, render_md=False)
        return active

    def save_list(self, active: ActiveListData, *, render_md: bool = True) -> None:
        active["updated_at"] = today_iso()
        atomic_write_json(self.list_path, active)
        if render_md:
            config = self.load_config()
            atomic_write_text(self.list_md_path, self.render_list_markdown(active, config))

    def sync_markdown_checkboxes(self, active: ActiveListData) -> bool:
        """Read manual [x]/[ ] toggles from lista.md so phone/Obsidian edits are preserved."""
        if not self.list_md_path.exists():
            return False
        try:
            md_text = self.list_md_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ShoppingError(f"Failed to read '{self.list_md_path}': {exc}", code="io_error") from exc
        config = self.load_config()
        current_store = ""
        current_aisle = ""
        by_store_aisle_title: dict[tuple[str, str, str], list[bool]] = {}
        by_store_title: dict[tuple[str, str], list[bool]] = {}

        for raw_line in md_text.splitlines():
            line = raw_line.strip()
            if line.startswith("## ") and not line.startswith("### "):
                current_store = normalize_text(line[3:])
                current_aisle = ""
                continue
            if line.startswith("### "):
                current_aisle = normalize_text(line[4:])
                continue
            match = re.match(r"^- \[([ xX])\] \*\*(.+?)\*\*", line)
            if match:
                is_checked = match.group(1).lower() == "x"
                title_norm = normalize_text(match.group(2))
                by_store_aisle_title.setdefault((current_store, current_aisle, title_norm), []).append(is_checked)
                by_store_title.setdefault((current_store, title_norm), []).append(is_checked)

        if not by_store_title:
            return False

        ordered_items = sorted(
            active["items"],
            key=lambda x: (
                normalize_text(x["store"] or config["default_store"]),
                normalize_text(x["aisle"] or "Altro"),
                normalize_text(display_title_for_entry(x)),
            ),
        )
        changed = False
        for item in ordered_items:
            store_norm = normalize_text(item["store"] or config["default_store"])
            aisle_norm = normalize_text(item["aisle"] or "Altro")
            title_norm = normalize_text(display_title_for_entry(item))
            full_key = (store_norm, aisle_norm, title_norm)
            fallback_key = (store_norm, title_norm)
            desired: bool | None = None
            if full_key in by_store_aisle_title and by_store_aisle_title[full_key]:
                desired = by_store_aisle_title[full_key].pop(0)
                if fallback_key in by_store_title and by_store_title[fallback_key]:
                    by_store_title[fallback_key].pop(0)
            elif fallback_key in by_store_title and by_store_title[fallback_key]:
                desired = by_store_title[fallback_key].pop(0)
            if desired is not None and bool(item["checked"]) != desired:
                item["checked"] = desired
                changed = True
        return changed

    def load_history(self) -> list[TripRecord]:
        if not self.history_jsonl_path.exists():
            return []
        try:
            raw_text = self.history_jsonl_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise ShoppingError(f"Failed to read '{self.history_jsonl_path}': {exc}", code="io_error") from exc
        records: list[TripRecord] = []
        for idx, raw_line in enumerate(raw_text.splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                parsed: object = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ShoppingError(
                    f"Corrupted JSON on line {idx} of '{self.history_jsonl_path}': {exc}",
                    code="corrupted_data",
                ) from exc
            if not isinstance(parsed, dict):
                raise ShoppingError(
                    f"Invalid JSON record on line {idx} of '{self.history_jsonl_path}': expected object.",
                    code="corrupted_data",
                )
            records.append(cast(TripRecord, parsed))
        return records

    def append_history(self, trip: TripRecord) -> None:
        append_jsonl(self.history_jsonl_path, trip)
        config = self.load_config()
        all_trips = self.load_history()
        atomic_write_text(self.history_md_path, self.render_history_markdown(all_trips, config))

    # -----------------------------------------------------------------------
    # Ordering & Markdown rendering
    # -----------------------------------------------------------------------

    def _sort_stores(self, store_names: list[str], config: ConfigData) -> list[str]:
        configured = [normalize_text(s) for s in config["stores"]]

        def key_fn(name: str) -> tuple[int, str]:
            norm = normalize_text(name)
            if norm in configured:
                return (configured.index(norm), norm)
            return (len(configured) + 1, norm)

        return sorted(store_names, key=key_fn)

    def _sort_aisles(self, aisle_names: list[str], config: ConfigData) -> list[str]:
        configured = [normalize_text(a) for a in config["aisles"]]
        altro_idx = configured.index("altro") if "altro" in configured else len(configured) + 2

        def key_fn(name: str) -> tuple[int, str]:
            norm = normalize_text(name)
            if norm in configured:
                return (configured.index(norm), norm)
            if norm == "altro":
                return (altro_idx + 100, norm)
            return (altro_idx - 1, norm)

        return sorted(aisle_names, key=key_fn)

    def _format_item_line(self, item: ActiveEntry, symbol: str, *, chat_links: bool = False) -> str:
        box = "x" if item["checked"] else " "
        title = display_title_for_entry(item)

        meta_parts: list[str] = []
        brand = item["brand"]
        if brand and brand.lower() not in INDIFFERENT_BRANDS:
            meta_parts.append(brand)
        size = item["size"]
        if size and normalize_text(size) not in normalize_text(title):
            meta_parts.append(size)
        meta_str = f" ({', '.join(meta_parts)})" if meta_parts else ""

        details: list[str] = [format_qty(item["qty"], item["unit"])]

        price = item["price"]
        if price is not None:
            price_unit = (item["price_unit"] or item["unit"] or "pz").strip()
            line_total = compute_line_total(item)
            qty = item["qty"]
            unit_norm = normalize_text(item["unit"] or "pz") or "pz"
            if line_total is not None and qty == 1 and unit_norm == "pz":
                details.append(f"~{format_eur(price, symbol)}")
            elif line_total is not None:
                details.append(f"~{format_eur(price, symbol)}/{price_unit} ({format_eur(line_total, symbol)})")
            else:
                details.append(f"~{format_eur(price, symbol)}/{price_unit}")

        for url_entry in item["urls"]:
            dest = f"<{url_entry['url']}>" if chat_links else url_entry["url"]
            details.append(f"[{url_entry['label']}]({dest})")

        tags: list[str] = []
        if item["one_off"]:
            tags.append("_(una tantum)_")
        elif item["override"]:
            tags.append("_(variante una tantum)_")

        notes = item["notes"]
        if notes:
            details.append(f"_{notes}_")

        suffix = " · ".join(details)
        tag_str = f" {' '.join(tags)}" if tags else ""
        return f"- [{box}] **{title}**{meta_str} — {suffix}{tag_str}"

    def compute_totals(self, items: Sequence[ActiveEntry]) -> TotalsData:
        total = 0.0
        priced_count = 0
        unpriced_count = 0
        for item in items:
            lt = compute_line_total(item)
            if lt is not None:
                total += lt
                priced_count += 1
            else:
                unpriced_count += 1
        return {
            "estimated_total": round(total, 2) if priced_count > 0 else None,
            "priced_count": priced_count,
            "unpriced_count": unpriced_count,
        }

    def render_list_markdown(
        self,
        active: ActiveListData,
        config: ConfigData,
        *,
        store_filter: str | None = None,
        aisle_filter: str | None = None,
        unchecked_only: bool = False,
        chat_links: bool = False,
    ) -> str:
        symbol = config["currency_symbol"]
        items: list[ActiveEntry] = list(active["items"])
        if store_filter:
            sf = normalize_text(store_filter)
            items = [i for i in items if normalize_text(i["store"]) == sf]
        if aisle_filter:
            af = normalize_text(aisle_filter)
            items = [i for i in items if normalize_text(i["aisle"]) == af]
        if unchecked_only:
            items = [i for i in items if not i["checked"]]

        lines: list[str] = ["# Lista della spesa", ""]
        updated = active["updated_at"]

        if not items:
            lines.append(f"_Aggiornata: {updated} · Lista vuota._")
            return "\n".join(lines) + "\n"

        grand = self.compute_totals(items)
        count_label = "1 articolo" if len(items) == 1 else f"{len(items)} articoli"
        header_parts = [f"Aggiornata: {updated}", count_label]
        if grand["estimated_total"] is not None:
            tot_str = f"Totale stimato: ~{format_eur(grand['estimated_total'], symbol)}"
            if grand["unpriced_count"] > 0:
                tot_str += f" (+{grand['unpriced_count']} senza prezzo)"
            header_parts.append(tot_str)
        lines.append(f"_{' · '.join(header_parts)}_")
        lines.append("")

        by_store: dict[str, list[ActiveEntry]] = {}
        for item in items:
            store_name = item["store"] or config["default_store"]
            by_store.setdefault(store_name, []).append(item)

        for store_name in self._sort_stores(list(by_store.keys()), config):
            store_items = by_store[store_name]
            store_totals = self.compute_totals(store_items)
            sc_label = "1 articolo" if len(store_items) == 1 else f"{len(store_items)} articoli"
            sub_parts = [sc_label]
            if store_totals["estimated_total"] is not None:
                st_str = f"Subtotale stimato: ~{format_eur(store_totals['estimated_total'], symbol)}"
                if store_totals["unpriced_count"] > 0:
                    st_str += f" (+{store_totals['unpriced_count']} senza prezzo)"
                sub_parts.append(st_str)

            lines.append(f"## {store_name}")
            lines.append(f"_{' · '.join(sub_parts)}_")
            lines.append("")

            by_aisle: dict[str, list[ActiveEntry]] = {}
            for item in store_items:
                aisle_name = item["aisle"] or "Altro"
                by_aisle.setdefault(aisle_name, []).append(item)

            for aisle_name in self._sort_aisles(list(by_aisle.keys()), config):
                lines.append(f"### {aisle_name}")
                aisle_items = sorted(by_aisle[aisle_name], key=lambda x: normalize_text(display_title_for_entry(x)))
                for item in aisle_items:
                    lines.append(self._format_item_line(item, symbol, chat_links=chat_links))
                lines.append("")

        return "\n".join(lines).rstrip() + "\n"

    def _format_catalog_line(self, item: CatalogItem, symbol: str, *, chat_links: bool = False) -> str:
        title = item["name"]

        meta_parts: list[str] = []
        brand = item["brand"]
        if brand and brand.lower() not in INDIFFERENT_BRANDS:
            meta_parts.append(brand)
        size = item["size"]
        if size and normalize_text(size) not in normalize_text(title):
            meta_parts.append(size)
        meta_str = f" ({', '.join(meta_parts)})" if meta_parts else ""

        details: list[str] = [f"qt. abituale {format_qty(item['default_qty'], item['unit'])}"]

        price = item["price"]
        if price is not None:
            price_unit = (item["price_unit"] or item["unit"] or "pz").strip()
            details.append(f"~{format_eur(price, symbol)}/{price_unit}")

        if item["ask_mode"] == "variant":
            if item["variants"]:
                details.append(f"varianti: {', '.join(item['variants'])}")
            else:
                details.append("chiedi variante")
        elif item["ask_mode"] == "always-ask":
            details.append("chiedi sempre")

        for url_entry in item["urls"]:
            dest = f"<{url_entry['url']}>" if chat_links else url_entry["url"]
            details.append(f"[{url_entry['label']}]({dest})")

        if item["notes"]:
            details.append(f"_{item['notes']}_")

        return f"- **{title}**{meta_str} (`{item['id']}`) — {' · '.join(details)}"

    def render_catalog_markdown(
        self,
        items: Sequence[CatalogItem],
        config: ConfigData,
        *,
        chat_links: bool = False,
    ) -> str:
        symbol = config["currency_symbol"]
        lines: list[str] = ["# Catalogo prodotti", ""]
        if not items:
            lines.append("_Catalogo vuoto._")
            return "\n".join(lines) + "\n"

        count_label = "1 prodotto" if len(items) == 1 else f"{len(items)} prodotti"
        lines.append(f"_{count_label}_")
        lines.append("")

        by_store: dict[str, list[CatalogItem]] = {}
        for item in items:
            store_name = item["store"] or config["default_store"]
            by_store.setdefault(store_name, []).append(item)

        for store_name in self._sort_stores(list(by_store.keys()), config):
            store_items = by_store[store_name]
            sc_label = "1 prodotto" if len(store_items) == 1 else f"{len(store_items)} prodotti"
            lines.append(f"## {store_name}")
            lines.append(f"_{sc_label}_")
            lines.append("")

            by_aisle: dict[str, list[CatalogItem]] = {}
            for item in store_items:
                aisle_name = item["aisle"] or "Altro"
                by_aisle.setdefault(aisle_name, []).append(item)

            for aisle_name in self._sort_aisles(list(by_aisle.keys()), config):
                lines.append(f"### {aisle_name}")
                aisle_items = sorted(by_aisle[aisle_name], key=lambda x: normalize_text(x["name"]))
                for item in aisle_items:
                    lines.append(self._format_catalog_line(item, symbol, chat_links=chat_links))
                lines.append("")

        return "\n".join(lines).rstrip() + "\n"

    def render_history_markdown(self, trips: Sequence[TripRecord], config: ConfigData) -> str:
        symbol = config["currency_symbol"]
        lines: list[str] = ["# Storico della spesa", ""]
        if not trips:
            lines.append("_Nessuna spesa registrata._")
            return "\n".join(lines) + "\n"

        for trip in reversed(trips):
            stores_str = ", ".join(trip["stores"]) or "Tutti i negozi"
            purchased = trip["purchased"]
            kept = trip["kept_in_scope"]
            est = trip["estimated_total"]
            meta = [f"{len(purchased)} comprati"]
            if kept:
                meta.append(f"{len(kept)} rimasti in lista")
            if est is not None:
                meta.append(f"totale stimato ~{format_eur(est, symbol)}")
            lines.append(f"## {trip['date']} — {stores_str}")
            lines.append(f"_{' · '.join(meta)}_")
            if trip["notes"]:
                lines.append(f"> {trip['notes']}")
            lines.append("")
            for item in purchased:
                title = display_title_for_entry(item)
                qty_str = format_qty(item["qty"], item["unit"])
                price_part = ""
                if item["price"] is not None:
                    lt = compute_line_total(item)
                    if lt is not None:
                        price_part = f" · ~{format_eur(lt, symbol)}"
                    else:
                        price_part = f" · ~{format_eur(item['price'], symbol)}"
                store_tag = f" [{item['store']}]" if len(trip["stores"]) > 1 else ""
                lines.append(f"- [x] **{title}** — {qty_str}{price_part}{store_tag}")
            if kept:
                kept_names = ", ".join(display_title_for_entry(k) for k in kept)
                lines.append(f"- _Non trovati / lasciati in lista:_ {kept_names}")
            lines.append("")

        return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Lookup & Matching Engine
# ---------------------------------------------------------------------------


def _catalog_search_keys(item: CatalogItem) -> list[str]:
    keys = [item["id"], item["name"], *item["aliases"]]
    seen: set[str] = set()
    unique: list[str] = []
    for k in keys:
        norm = normalize_text(k)
        if norm and norm not in seen:
            seen.add(norm)
            unique.append(norm)
    return unique


def _attach_active_info(item: CatalogItem, active: ActiveListData | None) -> LookupCandidate:
    enriched: LookupCandidate = {
        "id": item["id"],
        "name": item["name"],
        "aliases": list(item["aliases"]),
        "ask_mode": item["ask_mode"],
        "brand": item["brand"],
        "size": item["size"],
        "default_qty": item["default_qty"],
        "unit": item["unit"],
        "aisle": item["aisle"],
        "store": item["store"],
        "price": item["price"],
        "price_unit": item["price_unit"],
        "urls": clone_urls(item["urls"]),
        "variants": list(item["variants"]),
        "notes": item["notes"],
        "times_bought": item["times_bought"],
        "last_bought": item["last_bought"],
        "created_at": item["created_at"],
        "updated_at": item["updated_at"],
    }
    if active is not None:
        active_entries = [e for e in active["items"] if e["catalog_id"] == item["id"]]
        enriched["in_active_list"] = bool(active_entries)
        enriched["active_entries"] = active_entries
    return enriched


def lookup_catalog(query: str, catalog: CatalogData, active: ActiveListData | None = None) -> LookupResult:
    norm_q = normalize_text(query)
    if not norm_q:
        raise ShoppingError("Lookup query cannot be empty.", code="empty_query")

    items = list(catalog["items"].values())
    q_variants = italian_phrase_variants(query)

    exact_matches: list[CatalogItem] = []
    inflection_matches: list[CatalogItem] = []
    high_fuzzy: list[tuple[float, CatalogItem, str]] = []
    partial_candidates: list[tuple[float, CatalogItem, str]] = []
    q_tokens = set(norm_q.split())

    for item in items:
        keys = _catalog_search_keys(item)
        if norm_q in keys:
            exact_matches.append(item)
            continue

        matched_inflection = False
        for key in keys:
            if q_variants & italian_phrase_variants(key):
                inflection_matches.append(item)
                matched_inflection = True
                break
        if matched_inflection:
            continue

        best_score = 0.0
        best_reason = ""
        for key in keys:
            ratio = difflib.SequenceMatcher(None, norm_q, key).ratio()
            if ratio > best_score:
                best_score = ratio
                best_reason = "fuzzy"
            key_tokens = set(key.split())
            if len(norm_q) >= 3 and (q_tokens <= key_tokens or key_tokens <= q_tokens):
                token_score = min(
                    0.84,
                    0.72 + 0.12 * (len(q_tokens & key_tokens) / max(len(q_tokens), len(key_tokens))),
                )
                if token_score > best_score:
                    best_score = token_score
                    best_reason = "token"

        if best_score >= 0.86 and best_reason == "fuzzy":
            high_fuzzy.append((best_score, item, "fuzzy"))
        elif best_score >= 0.65:
            partial_candidates.append((best_score, item, best_reason))

    if len(exact_matches) == 1:
        match = _attach_active_info(exact_matches[0], active)
        return {
            "query": query,
            "status": "exact",
            "match_type": "exact",
            "score": 1.0,
            "match": match,
            "candidates": [match],
        }
    if len(exact_matches) > 1:
        return {
            "query": query,
            "status": "ambiguous",
            "match_type": "exact",
            "score": None,
            "match": None,
            "candidates": [_attach_active_info(i, active) for i in exact_matches],
        }

    if len(inflection_matches) == 1:
        match = _attach_active_info(inflection_matches[0], active)
        return {
            "query": query,
            "status": "exact",
            "match_type": "inflection",
            "score": 0.95,
            "match": match,
            "candidates": [match],
        }
    if len(inflection_matches) > 1:
        return {
            "query": query,
            "status": "ambiguous",
            "match_type": "inflection",
            "score": None,
            "match": None,
            "candidates": [_attach_active_info(i, active) for i in inflection_matches],
        }

    all_cands = sorted(high_fuzzy + partial_candidates, key=lambda x: x[0], reverse=True)
    if all_cands:
        if len(high_fuzzy) == 1 and (len(all_cands) == 1 or high_fuzzy[0][0] - all_cands[1][0] >= 0.15):
            score, item, reason = high_fuzzy[0]
            match = _attach_active_info(item, active)
            return {
                "query": query,
                "status": "exact",
                "match_type": reason,
                "score": round(score, 3),
                "match": match,
                "candidates": [match],
            }
        return {
            "query": query,
            "status": "ambiguous",
            "match_type": "candidate",
            "score": None,
            "match": None,
            "candidates": [_attach_active_info(item, active) for _, item, _ in all_cands[:5]],
        }

    return {
        "query": query,
        "status": "not_found",
        "match_type": None,
        "score": None,
        "match": None,
        "candidates": [],
    }


def resolve_catalog_item(query: str, catalog: CatalogData) -> CatalogItem:
    if query in catalog["items"]:
        return catalog["items"][query]
    res = lookup_catalog(query, catalog)
    if res["status"] == "exact" and res["match"] is not None:
        return catalog["items"][res["match"]["id"]]
    if res["status"] == "ambiguous":
        ids = [c["id"] for c in res["candidates"]]
        raise ShoppingError(
            f"Ambiguous catalog item '{query}'. Candidates: {', '.join(ids)}.",
            code="ambiguous_item",
            details={"candidates": res["candidates"]},
        )
    raise ShoppingError(f"Catalog item '{query}' not found.", code="not_found")


def match_active_entries(
    query: str,
    entries: Sequence[ActiveEntry],
    catalog: CatalogData,
    *,
    store_filter: str | None = None,
) -> list[ActiveEntry]:
    pool: list[ActiveEntry] = list(entries)
    if store_filter:
        sf = normalize_text(store_filter)
        pool = [e for e in pool if normalize_text(e["store"]) == sf]

    norm_q = normalize_text(query)
    q_vars = italian_phrase_variants(query)

    exact_id = [
        e for e in pool
        if normalize_text(e["entry_id"]) == norm_q
        or (e["catalog_id"] is not None and normalize_text(e["catalog_id"]) == norm_q)
    ]
    if exact_id:
        return exact_id

    exact_name: list[ActiveEntry] = []
    inflection_hits: list[ActiveEntry] = []
    partial_hits: list[tuple[float, ActiveEntry]] = []

    for entry in pool:
        keys: list[str] = [entry["name"], display_title_for_entry(entry)]
        if entry["variant"]:
            keys.append(entry["variant"])
        cat_id = entry["catalog_id"]
        if cat_id and cat_id in catalog["items"]:
            cat_item = catalog["items"][cat_id]
            keys.extend([cat_item["id"], cat_item["name"], *cat_item["aliases"]])

        norm_keys = [normalize_text(k) for k in keys if normalize_text(k)]
        if norm_q in norm_keys:
            exact_name.append(entry)
            continue

        if any(q_vars & italian_phrase_variants(k) for k in norm_keys):
            inflection_hits.append(entry)
            continue

        best = 0.0
        q_tokens = set(norm_q.split())
        for nk in norm_keys:
            ratio = difflib.SequenceMatcher(None, norm_q, nk).ratio()
            best = max(best, ratio)
            nk_tokens = set(nk.split())
            if len(norm_q) >= 3 and (q_tokens <= nk_tokens or nk_tokens <= q_tokens):
                best = max(best, 0.78)
        if best >= 0.72:
            partial_hits.append((best, entry))

    if exact_name:
        return exact_name
    if inflection_hits:
        return inflection_hits
    if partial_hits:
        partial_hits.sort(key=lambda x: x[0], reverse=True)
        top_score = partial_hits[0][0]
        return [e for score, e in partial_hits if top_score - score <= 0.08]
    return []


def build_entry_id(base_slug: str, variant: str | None, store_name: str) -> str:
    parts = [base_slug]
    if variant:
        parts.append(slugify(variant))
    parts.append(slugify(store_name))
    return "__".join(parts)


# ---------------------------------------------------------------------------
# Command handlers
# ---------------------------------------------------------------------------


def cmd_init(store: ShoppingStore, _args: CLIArgs) -> JsonPayload:
    res = store.ensure_initialized()
    return {"ok": True, "action": "init", **res}


def cmd_lookup(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    catalog = store.load_catalog()
    active = store.load_list(sync_md=True)
    results = [lookup_catalog(q, catalog, active) for q in args.queries]
    if len(results) == 1:
        single = results[0]
        return {
            "ok": True,
            "action": "lookup",
            "query": single["query"],
            "status": single["status"],
            "match_type": single["match_type"],
            "score": single["score"],
            "match": single["match"],
            "candidates": single["candidates"],
            "results": results,
        }
    return {"ok": True, "action": "lookup", "results": results}


def cmd_catalog_add(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    if not args.name or not args.name.strip():
        raise ShoppingError("--name is required.", code="missing_argument")
    config = store.load_config()
    catalog = store.load_catalog()

    clean_name = args.name.strip()
    item_id = slugify(args.id or clean_name)
    if item_id in catalog["items"]:
        raise ShoppingError(
            f"Catalog item '{item_id}' already exists. Use 'catalog update --item {item_id}' instead.",
            code="already_exists",
        )

    ask_mode: AskMode = parse_ask_mode(args.ask_mode) if args.ask_mode else ("variant" if args.variants else "auto")

    aliases: list[str] = []
    seen_aliases: set[str] = set()
    for raw_alias in args.aliases:
        cleaned = raw_alias.strip()
        norm = normalize_text(cleaned)
        if norm and norm not in seen_aliases:
            seen_aliases.add(norm)
            aliases.append(cleaned)

    collisions: list[str] = []
    candidate_keys = {normalize_text(item_id), normalize_text(clean_name), *seen_aliases}
    for existing_id, existing_item in catalog["items"].items():
        overlap = candidate_keys & set(_catalog_search_keys(existing_item))
        if overlap:
            collisions.append(f"{existing_id} ({', '.join(sorted(overlap))})")
    if collisions:
        raise ShoppingError(
            f"Alias/identifier collision with existing catalog items: {'; '.join(collisions)}.",
            code="alias_collision",
        )

    unit = require_non_empty_str(args.unit, field_name="unit") if args.unit is not None else "pz"
    aisle = require_non_empty_str(args.aisle, field_name="aisle") if args.aisle is not None else "Altro"
    item_store = require_non_empty_str(args.store, field_name="store") if args.store is not None else config["default_store"]
    price = parse_price(args.price) if args.price is not None else None
    price_unit = clean_optional_str(args.price_unit) or unit
    urls = merge_urls([], args.urls)
    variants = [v.strip() for v in args.variants if v.strip()]
    today = today_iso()

    item: CatalogItem = {
        "id": item_id,
        "name": clean_name,
        "aliases": aliases,
        "ask_mode": ask_mode,
        "brand": normalize_brand(args.brand),
        "size": clean_optional_str(args.size),
        "default_qty": parse_qty(args.qty) if args.qty is not None else 1,
        "unit": unit,
        "aisle": aisle,
        "store": item_store,
        "price": price,
        "price_unit": price_unit,
        "urls": urls,
        "variants": variants,
        "notes": clean_optional_str(args.notes) or "",
        "times_bought": 0,
        "last_bought": None,
        "created_at": today,
        "updated_at": today,
    }

    catalog["items"][item_id] = item
    store.save_catalog(catalog)
    return {"ok": True, "action": "catalog_add", "item": item}


def cmd_catalog_update(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    if not args.item:
        raise ShoppingError("--item is required.", code="missing_argument")
    catalog = store.load_catalog()
    item = resolve_catalog_item(args.item, catalog)
    item_id = item["id"]
    old_store = item["store"]
    old_unit = item["unit"]

    if args.name is not None:
        new_name = require_non_empty_str(args.name, field_name="name")
        norm_new_name = normalize_text(new_name)
        for other_id, other_item in catalog["items"].items():
            if other_id != item_id and norm_new_name in set(_catalog_search_keys(other_item)):
                raise ShoppingError(
                    f"Name '{new_name}' collides with existing catalog item '{other_id}'.",
                    code="alias_collision",
                )
        item["name"] = new_name
    if args.ask_mode is not None:
        item["ask_mode"] = parse_ask_mode(args.ask_mode)
    if args.brand is not None:
        item["brand"] = normalize_brand(args.brand)
    if args.size is not None:
        item["size"] = clean_optional_str(args.size)
    if args.qty is not None:
        item["default_qty"] = parse_qty(args.qty)
    if args.unit is not None:
        item["unit"] = require_non_empty_str(args.unit, field_name="unit")
        if args.price_unit is None and normalize_text(item["price_unit"]) == normalize_text(old_unit):
            item["price_unit"] = item["unit"]
    if args.aisle is not None:
        item["aisle"] = require_non_empty_str(args.aisle, field_name="aisle")
    if args.store is not None:
        item["store"] = require_non_empty_str(args.store, field_name="store")
    if args.price is not None:
        item["price"] = parse_price(args.price)
    if args.price_unit is not None:
        item["price_unit"] = clean_optional_str(args.price_unit) or item["unit"]
    if args.notes is not None:
        item["notes"] = clean_optional_str(args.notes) or ""

    if args.add_aliases:
        existing_norms = {normalize_text(a) for a in item["aliases"]}
        for raw_a in args.add_aliases:
            cleaned = raw_a.strip()
            norm = normalize_text(cleaned)
            if not norm or norm in existing_norms:
                continue
            for other_id, other_item in catalog["items"].items():
                if other_id != item_id and norm in set(_catalog_search_keys(other_item)):
                    raise ShoppingError(
                        f"Alias '{cleaned}' collides with existing catalog item '{other_id}'.",
                        code="alias_collision",
                    )
            item["aliases"].append(cleaned)
            existing_norms.add(norm)

    if args.remove_aliases:
        rem_norms = {normalize_text(a) for a in args.remove_aliases}
        item["aliases"] = [a for a in item["aliases"] if normalize_text(a) not in rem_norms]

    if args.add_variants:
        existing_v = {normalize_text(v) for v in item["variants"]}
        for raw_v in args.add_variants:
            cleaned = raw_v.strip()
            if cleaned and normalize_text(cleaned) not in existing_v:
                item["variants"].append(cleaned)
                existing_v.add(normalize_text(cleaned))

    if args.remove_variants:
        rem_v = {normalize_text(v) for v in args.remove_variants}
        item["variants"] = [v for v in item["variants"] if normalize_text(v) not in rem_v]

    if args.urls or args.replace_urls:
        item["urls"] = merge_urls(item["urls"], args.urls, replace=args.replace_urls)

    if args.remove_urls:
        item["urls"], _ = remove_url_entries(item["urls"], args.remove_urls)

    item["updated_at"] = today_iso()
    store.save_catalog(catalog)

    synced_entries: list[str] = []
    if args.sync_active:
        active = store.load_list(sync_md=True)
        changed = False
        existing_ids = {e["entry_id"] for e in active["items"]}
        for entry in active["items"]:
            if entry["catalog_id"] == item_id and not entry["override"]:
                entry_changed = False
                if args.name is not None:
                    entry["name"] = item["name"]
                    entry_changed = True
                if args.brand is not None:
                    entry["brand"] = item["brand"]
                    entry_changed = True
                if args.size is not None:
                    entry["size"] = item["size"]
                    entry_changed = True
                if args.unit is not None:
                    old_entry_unit = entry["unit"]
                    entry["unit"] = item["unit"]
                    if args.price_unit is None and normalize_text(entry["price_unit"]) == normalize_text(old_entry_unit):
                        entry["price_unit"] = item["price_unit"]
                    entry_changed = True
                if args.aisle is not None:
                    entry["aisle"] = item["aisle"]
                    entry_changed = True
                if args.store is not None and normalize_text(entry["store"]) == normalize_text(old_store):
                    old_eid = entry["entry_id"]
                    new_eid = build_entry_id(item_id, entry["variant"], item["store"])
                    if new_eid == old_eid or new_eid not in existing_ids:
                        entry["store"] = item["store"]
                        if new_eid != old_eid:
                            existing_ids.discard(old_eid)
                            entry["entry_id"] = new_eid
                            existing_ids.add(new_eid)
                        entry_changed = True
                if args.price is not None:
                    entry["price"] = item["price"]
                    entry_changed = True
                if args.price_unit is not None:
                    entry["price_unit"] = item["price_unit"]
                    entry_changed = True
                if args.notes is not None:
                    entry["notes"] = item["notes"]
                    entry_changed = True
                if args.urls or args.replace_urls or args.remove_urls:
                    entry["urls"] = clone_urls(item["urls"])
                    entry_changed = True
                if entry_changed:
                    synced_entries.append(entry["entry_id"])
                    changed = True
        if changed:
            store.save_list(active)

    return {"ok": True, "action": "catalog_update", "item": item, "synced_active_entries": synced_entries}


def cmd_catalog_url_add(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    if not args.item:
        raise ShoppingError("--item is required.", code="missing_argument")
    catalog = store.load_catalog()
    item = resolve_catalog_item(args.item, catalog)
    item["urls"] = merge_urls(item["urls"], args.urls)
    item["updated_at"] = today_iso()
    store.save_catalog(catalog)

    synced_entries: list[str] = []
    if args.sync_active:
        active = store.load_list(sync_md=True)
        changed = False
        for entry in active["items"]:
            if entry["catalog_id"] == item["id"] and not entry["override"]:
                entry["urls"] = merge_urls(entry["urls"], args.urls)
                synced_entries.append(entry["entry_id"])
                changed = True
        if changed:
            store.save_list(active)

    return {"ok": True, "action": "catalog_url_add", "item": item, "synced_active_entries": synced_entries}


def cmd_catalog_url_remove(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    if not args.item:
        raise ShoppingError("--item is required.", code="missing_argument")
    catalog = store.load_catalog()
    item = resolve_catalog_item(args.item, catalog)
    item["urls"], removed = remove_url_entries(item["urls"], args.targets)
    if removed == 0:
        raise ShoppingError(f"No matching URL found on '{item['id']}'.", code="url_not_found")
    item["updated_at"] = today_iso()
    store.save_catalog(catalog)

    synced_entries: list[str] = []
    if args.sync_active:
        active = store.load_list(sync_md=True)
        changed = False
        for entry in active["items"]:
            if entry["catalog_id"] == item["id"] and not entry["override"]:
                updated_urls, entry_removed = remove_url_entries(entry["urls"], args.targets)
                if entry_removed > 0:
                    entry["urls"] = updated_urls
                    synced_entries.append(entry["entry_id"])
                    changed = True
        if changed:
            store.save_list(active)

    return {
        "ok": True,
        "action": "catalog_url_remove",
        "removed": removed,
        "item": item,
        "synced_active_entries": synced_entries,
    }


def cmd_catalog_get(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    if not args.item:
        raise ShoppingError("--item is required.", code="missing_argument")
    catalog = store.load_catalog()
    item = resolve_catalog_item(args.item, catalog)
    return {"ok": True, "action": "catalog_get", "item": item}


def cmd_catalog_list(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    config = store.load_config()
    catalog = store.load_catalog()
    items = list(catalog["items"].values())
    if args.store:
        sf = normalize_text(args.store)
        items = [i for i in items if normalize_text(i["store"]) == sf]
    if args.aisle:
        af = normalize_text(args.aisle)
        items = [i for i in items if normalize_text(i["aisle"]) == af]
    if args.search:
        sq = normalize_text(args.search)
        items = [
            i for i in items
            if sq in normalize_text(i["name"])
            or sq in normalize_text(i["id"])
            or any(sq in normalize_text(a) for a in i["aliases"])
            or sq in normalize_text(i["brand"])
        ]
    items.sort(key=lambda x: (normalize_text(x["store"]), normalize_text(x["aisle"]), normalize_text(x["name"])))
    markdown = store.render_catalog_markdown(items, config, chat_links=args.chat)
    return {"ok": True, "action": "catalog_list", "count": len(items), "items": items, "markdown": markdown}


def cmd_catalog_remove(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    if not args.item:
        raise ShoppingError("--item is required.", code="missing_argument")
    catalog = store.load_catalog()
    item = resolve_catalog_item(args.item, catalog)
    removed = catalog["items"].pop(item["id"])
    store.save_catalog(catalog)
    return {"ok": True, "action": "catalog_remove", "removed": removed}


def cmd_list_add(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    config = store.load_config()
    catalog = store.load_catalog()
    active = store.load_list(sync_md=True)

    is_override = False
    if args.one_off:
        raw_name = (args.name or args.item or "").strip()
        if not raw_name:
            raise ShoppingError("Provide --name (or --item) when adding a --one-off item.", code="missing_argument")
        item_store = require_non_empty_str(args.store, field_name="store") if args.store is not None else config["default_store"]
        variant = clean_optional_str(args.variant)
        entry_id = build_entry_id(f"oneoff-{slugify(raw_name)}", variant, item_store)
        unit = require_non_empty_str(args.unit, field_name="unit") if args.unit is not None else "pz"
        aisle = require_non_empty_str(args.aisle, field_name="aisle") if args.aisle is not None else "Altro"
        qty = parse_qty(args.qty) if args.qty is not None else 1
        price = parse_price(args.price) if args.price is not None else None
        price_unit = clean_optional_str(args.price_unit) or unit
        new_entry: ActiveEntry = {
            "entry_id": entry_id,
            "catalog_id": None,
            "name": raw_name,
            "variant": variant,
            "brand": normalize_brand(args.brand),
            "size": clean_optional_str(args.size),
            "qty": qty,
            "unit": unit,
            "aisle": aisle,
            "store": item_store,
            "price": price,
            "price_unit": price_unit,
            "urls": merge_urls([], args.urls),
            "notes": clean_optional_str(args.notes) or "",
            "one_off": True,
            "override": False,
            "checked": False,
            "added_at": today_iso(),
        }
    else:
        if not args.item:
            raise ShoppingError("--item is required (or pass --one-off --name <name>).", code="missing_argument")
        cat_item = resolve_catalog_item(args.item, catalog)
        item_store = (
            require_non_empty_str(args.store, field_name="store")
            if args.store is not None
            else (cat_item["store"] or config["default_store"])
        )
        variant = clean_optional_str(args.variant)
        entry_id = build_entry_id(cat_item["id"], variant, item_store)
        unit = require_non_empty_str(args.unit, field_name="unit") if args.unit is not None else (cat_item["unit"] or "pz")
        qty = parse_qty(args.qty) if args.qty is not None else cat_item["default_qty"]
        price = parse_price(args.price) if args.price is not None else cat_item["price"]
        price_unit = clean_optional_str(args.price_unit) or cat_item["price_unit"] or unit
        name = require_non_empty_str(args.name, field_name="name") if args.name is not None else cat_item["name"]
        brand = normalize_brand(args.brand) if args.brand is not None else cat_item["brand"]
        size = clean_optional_str(args.size) if args.size is not None else cat_item["size"]
        aisle = require_non_empty_str(args.aisle, field_name="aisle") if args.aisle is not None else cat_item["aisle"]
        notes = (clean_optional_str(args.notes) or "") if args.notes is not None else cat_item["notes"]
        urls = merge_urls(cat_item["urls"], args.urls, replace=args.replace_urls)

        is_override = args.override or any(
            [
                args.name is not None and name != cat_item["name"],
                args.brand is not None and brand != cat_item["brand"],
                args.size is not None and size != cat_item["size"],
            ]
        )

        new_entry = {
            "entry_id": entry_id,
            "catalog_id": cat_item["id"],
            "name": name,
            "variant": variant,
            "brand": brand,
            "size": size,
            "qty": qty,
            "unit": unit,
            "aisle": aisle,
            "store": item_store,
            "price": price,
            "price_unit": price_unit,
            "urls": urls,
            "notes": notes,
            "one_off": False,
            "override": is_override,
            "checked": False,
            "added_at": today_iso(),
        }

    for existing in active["items"]:
        if existing["entry_id"] == new_entry["entry_id"]:
            if args.override or is_override:
                updated_qty: int | float = new_entry["qty"]
                if args.increment:
                    updated_qty = parse_qty(float(existing["qty"]) + float(new_entry["qty"]))
                elif not args.set_qty and args.qty is None:
                    updated_qty = existing["qty"]
                existing.update(new_entry)
                existing["qty"] = updated_qty
                existing["checked"] = False
                store.save_list(active)
                return {"ok": True, "action": "list_add", "status": "overridden", "entry": existing}
            if args.increment:
                existing["qty"] = parse_qty(float(existing["qty"]) + float(new_entry["qty"]))
                existing["checked"] = False
                if args.price is not None:
                    existing["price"] = new_entry["price"]
                if args.urls:
                    existing["urls"] = merge_urls(existing["urls"], args.urls)
                if args.notes is not None:
                    existing["notes"] = new_entry["notes"]
                store.save_list(active)
                return {"ok": True, "action": "list_add", "status": "incremented", "entry": existing}
            if args.set_qty:
                existing["qty"] = new_entry["qty"]
                existing["checked"] = False
                if args.price is not None:
                    existing["price"] = new_entry["price"]
                if args.urls:
                    existing["urls"] = merge_urls(existing["urls"], args.urls)
                if args.notes is not None:
                    existing["notes"] = new_entry["notes"]
                store.save_list(active)
                return {"ok": True, "action": "list_add", "status": "updated", "entry": existing}
            checked_note = " (already checked off)" if existing["checked"] else ""
            return {
                "ok": True,
                "action": "list_add",
                "status": "already_in_list",
                "entry": existing,
                "message": (
                    f"'{display_title_for_entry(existing)}' is already in the active list "
                    f"for {existing['store']} ({format_qty(existing['qty'], existing['unit'])}){checked_note}. "
                    "Pass --increment or --set-qty to adjust."
                ),
            }

    active["items"].append(new_entry)
    store.save_list(active)
    return {"ok": True, "action": "list_add", "status": "added", "entry": new_entry}


def cmd_list_update(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    if not args.item:
        raise ShoppingError("--item is required.", code="missing_argument")
    catalog = store.load_catalog()
    active = store.load_list(sync_md=True)

    matches = match_active_entries(args.item, active["items"], catalog, store_filter=args.filter_store)
    if not matches:
        raise ShoppingError(f"No active list item matches '{args.item}'.", code="not_found")
    if len(matches) > 1:
        raise ShoppingError(
            f"Multiple active list items match '{args.item}': {', '.join(m['entry_id'] for m in matches)}.",
            code="ambiguous_item",
            details={"matches": matches},
        )

    entry = matches[0]
    old_entry_unit = entry["unit"]
    if args.name is not None:
        entry["name"] = require_non_empty_str(args.name, field_name="name")
    if args.variant is not None:
        entry["variant"] = clean_optional_str(args.variant)
    if args.brand is not None:
        entry["brand"] = normalize_brand(args.brand)
    if args.size is not None:
        entry["size"] = clean_optional_str(args.size)
    if args.qty is not None:
        entry["qty"] = parse_qty(args.qty)
    if args.add_qty is not None:
        entry["qty"] = parse_qty(float(entry["qty"]) + float(parse_qty(args.add_qty)))
    if args.unit is not None:
        entry["unit"] = require_non_empty_str(args.unit, field_name="unit")
        if args.price_unit is None and normalize_text(entry["price_unit"]) == normalize_text(old_entry_unit):
            entry["price_unit"] = entry["unit"]
    if args.aisle is not None:
        entry["aisle"] = require_non_empty_str(args.aisle, field_name="aisle")
    if args.store is not None:
        entry["store"] = require_non_empty_str(args.store, field_name="store")
    if args.price is not None:
        entry["price"] = parse_price(args.price)
    if args.price_unit is not None:
        entry["price_unit"] = clean_optional_str(args.price_unit) or entry["unit"]
    if args.notes is not None:
        entry["notes"] = clean_optional_str(args.notes) or ""
    if args.urls or args.replace_urls:
        entry["urls"] = merge_urls(entry["urls"], args.urls, replace=args.replace_urls)
    if args.remove_urls:
        entry["urls"], _ = remove_url_entries(entry["urls"], args.remove_urls)
    if args.override:
        entry["override"] = True

    base_slug = entry["catalog_id"] or f"oneoff-{slugify(entry['name'])}"
    new_entry_id = build_entry_id(base_slug, entry["variant"], entry["store"])
    if new_entry_id != entry["entry_id"]:
        if any(e["entry_id"] == new_entry_id for e in active["items"] if e is not entry):
            raise ShoppingError(
                f"Cannot update entry: another active list entry already exists with id '{new_entry_id}'.",
                code="duplicate_entry",
            )
        entry["entry_id"] = new_entry_id

    synced_catalog = False
    cat_id = entry["catalog_id"]
    if args.sync_catalog and cat_id is not None and cat_id in catalog["items"]:
        cat_item = catalog["items"][cat_id]
        if args.name is not None:
            norm_new_name = normalize_text(entry["name"])
            for other_id, other_item in catalog["items"].items():
                if other_id != cat_id and norm_new_name in set(_catalog_search_keys(other_item)):
                    raise ShoppingError(
                        f"Name '{entry['name']}' collides with existing catalog item '{other_id}'.",
                        code="alias_collision",
                    )
            cat_item["name"] = entry["name"]
        if args.brand is not None:
            cat_item["brand"] = entry["brand"]
        if args.size is not None:
            cat_item["size"] = entry["size"]
        if args.unit is not None:
            old_cat_unit = cat_item["unit"]
            cat_item["unit"] = entry["unit"]
            if args.price_unit is None and normalize_text(cat_item["price_unit"]) == normalize_text(old_cat_unit):
                cat_item["price_unit"] = entry["unit"]
        if args.aisle is not None:
            cat_item["aisle"] = entry["aisle"]
        if args.store is not None:
            cat_item["store"] = entry["store"]
        if args.price is not None:
            cat_item["price"] = entry["price"]
        if args.price_unit is not None:
            cat_item["price_unit"] = entry["price_unit"]
        if args.notes is not None:
            cat_item["notes"] = entry["notes"]
        if args.urls or args.replace_urls or args.remove_urls:
            cat_item["urls"] = clone_urls(entry["urls"])
        cat_item["updated_at"] = today_iso()
        store.save_catalog(catalog)
        synced_catalog = True

    store.save_list(active)
    return {"ok": True, "action": "list_update", "entry": entry, "synced_catalog": synced_catalog}


def cmd_list_remove(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    catalog = store.load_catalog()
    active = store.load_list(sync_md=True)

    to_remove_ids: set[str] = set()
    removed_entries: list[ActiveEntry] = []
    for query in args.items:
        matches = match_active_entries(query, active["items"], catalog, store_filter=args.store)
        if not matches:
            raise ShoppingError(f"No active list item matches '{query}'.", code="not_found")
        if len(matches) > 1 and not args.all_matches:
            raise ShoppingError(
                f"Multiple active list items match '{query}': {', '.join(m['entry_id'] for m in matches)}. "
                "Specify --store, exact entry_id, or --all-matches.",
                code="ambiguous_item",
                details={"matches": matches},
            )
        for m in matches:
            if m["entry_id"] not in to_remove_ids:
                to_remove_ids.add(m["entry_id"])
                removed_entries.append(m)

    active["items"] = [e for e in active["items"] if e["entry_id"] not in to_remove_ids]
    store.save_list(active)
    return {"ok": True, "action": "list_remove", "removed_count": len(removed_entries), "removed": removed_entries}


def cmd_list_set_checked(store: ShoppingStore, args: CLIArgs, *, checked: bool) -> JsonPayload:
    store.ensure_initialized()
    catalog = store.load_catalog()
    active = store.load_list(sync_md=True)

    seen_ids: set[str] = set()
    updated: list[ActiveEntry] = []
    for query in args.items:
        matches = match_active_entries(query, active["items"], catalog, store_filter=args.store)
        if not matches:
            raise ShoppingError(f"No active list item matches '{query}'.", code="not_found")
        if len(matches) > 1 and not args.all_matches:
            raise ShoppingError(
                f"Multiple active list items match '{query}': {', '.join(m['entry_id'] for m in matches)}.",
                code="ambiguous_item",
                details={"matches": matches},
            )
        for m in matches:
            m["checked"] = checked
            if m["entry_id"] not in seen_ids:
                seen_ids.add(m["entry_id"])
                updated.append(m)

    store.save_list(active)
    return {
        "ok": True,
        "action": "list_check" if checked else "list_uncheck",
        "updated_count": len(updated),
        "updated": updated,
    }


def cmd_list_check(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    return cmd_list_set_checked(store, args, checked=True)


def cmd_list_uncheck(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    return cmd_list_set_checked(store, args, checked=False)


def cmd_list_show(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    config = store.load_config()
    active = store.load_list(sync_md=True)

    items: list[ActiveEntry] = list(active["items"])
    if args.store:
        sf = normalize_text(args.store)
        items = [i for i in items if normalize_text(i["store"]) == sf]
    if args.aisle:
        af = normalize_text(args.aisle)
        items = [i for i in items if normalize_text(i["aisle"]) == af]
    if args.unchecked_only:
        items = [i for i in items if not i["checked"]]

    totals = store.compute_totals(items)
    markdown = store.render_list_markdown(
        active,
        config,
        store_filter=args.store,
        aisle_filter=args.aisle,
        unchecked_only=args.unchecked_only,
        chat_links=args.chat,
    )

    by_store_items: dict[str, list[ActiveEntry]] = {}
    for item in items:
        s = item["store"] or config["default_store"]
        by_store_items.setdefault(s, []).append(item)
    store_summaries: dict[str, TotalsData] = {s: store.compute_totals(s_items) for s, s_items in by_store_items.items()}

    return {
        "ok": True,
        "action": "list_show",
        "count": len(items),
        "items": items,
        "totals": totals,
        "store_totals": store_summaries,
        "lista_md_path": str(store.list_md_path),
        "markdown": markdown,
    }


def cmd_list_render(store: ShoppingStore, _args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    active = store.load_list(sync_md=True)
    store.save_list(active, render_md=True)
    return {"ok": True, "action": "list_render", "lista_md_path": str(store.list_md_path)}


def cmd_close(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    catalog = store.load_catalog()
    active = store.load_list(sync_md=True)

    all_items = active["items"]
    if args.store:
        sf = normalize_text(args.store)
        in_scope = [i for i in all_items if normalize_text(i["store"]) == sf]
        out_of_scope = [i for i in all_items if normalize_text(i["store"]) != sf]
    else:
        in_scope = list(all_items)
        out_of_scope = []

    if not in_scope:
        scope_msg = f" for store '{args.store}'" if args.store else ""
        raise ShoppingError(f"Active shopping list is empty{scope_msg}.", code="empty_list")

    excluded_ids: set[str] = set()
    for exc_query in args.except_items:
        matches = match_active_entries(exc_query, in_scope, catalog)
        if not matches:
            raise ShoppingError(
                f"Excluded item '{exc_query}' was not found in the active list scope. Aborting close to avoid data loss.",
                code="except_not_found",
            )
        for m in matches:
            excluded_ids.add(m["entry_id"])

    purchased: list[ActiveEntry] = []
    kept_in_scope: list[ActiveEntry] = []

    for item in in_scope:
        if item["entry_id"] in excluded_ids:
            kept_in_scope.append(clone_active_entry(item, checked=False))
        elif args.checked_only and not item["checked"]:
            kept_in_scope.append(clone_active_entry(item))
        else:
            purchased.append(clone_active_entry(item, checked=True))

    if not purchased:
        raise ShoppingError(
            "No items selected as purchased (all items were excluded or unchecked).",
            code="nothing_to_close",
        )

    trip_date = parse_iso_date(args.date) if args.date is not None else today_iso()
    totals = store.compute_totals(purchased)
    stores_involved = sorted({p["store"] for p in purchased})

    catalog_updated = False
    today = today_iso()
    for p in purchased:
        cat_id = p["catalog_id"]
        if cat_id is not None and cat_id in catalog["items"]:
            cat_item = catalog["items"][cat_id]
            cat_item["times_bought"] = int(cat_item["times_bought"]) + 1
            prev_last_bought = cat_item["last_bought"]
            if prev_last_bought is None or trip_date >= prev_last_bought:
                cat_item["last_bought"] = trip_date
            cat_item["updated_at"] = today
            catalog_updated = True
    if catalog_updated:
        store.save_catalog(catalog)

    trip_record: TripRecord = {
        "date": trip_date,
        "stores": stores_involved,
        "purchased_count": len(purchased),
        "purchased": purchased,
        "kept_in_scope": kept_in_scope,
        "estimated_total": totals["estimated_total"],
        "unpriced_count": totals["unpriced_count"],
        "notes": clean_optional_str(args.notes) or "",
    }
    store.append_history(trip_record)

    active["items"] = out_of_scope + kept_in_scope
    store.save_list(active)

    return {
        "ok": True,
        "action": "close",
        "date": trip_date,
        "stores": stores_involved,
        "purchased_count": len(purchased),
        "purchased": purchased,
        "kept_in_scope_count": len(kept_in_scope),
        "kept_in_scope": kept_in_scope,
        "remaining_total_count": len(active["items"]),
        "estimated_total": totals["estimated_total"],
        "unpriced_count": totals["unpriced_count"],
    }


def cmd_history(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    trips = store.load_history()

    if args.store:
        sf = normalize_text(args.store)
        trips = [t for t in trips if any(normalize_text(s) == sf for s in t["stores"])]

    if args.item:
        q = normalize_text(args.item)
        filtered: list[TripRecord] = []
        for t in trips:
            matched_items = [
                p for p in t["purchased"]
                if q in normalize_text(p["name"])
                or (p["catalog_id"] is not None and q in normalize_text(p["catalog_id"]))
            ]
            if matched_items:
                matched_totals = store.compute_totals(matched_items)
                t_copy: TripRecord = {
                    "date": t["date"],
                    "stores": list(t["stores"]),
                    "purchased_count": len(matched_items),
                    "purchased": matched_items,
                    "kept_in_scope": list(t["kept_in_scope"]),
                    "estimated_total": matched_totals["estimated_total"],
                    "unpriced_count": matched_totals["unpriced_count"],
                    "notes": t["notes"],
                }
                filtered.append(t_copy)
        trips = filtered

    trips = list(reversed(trips))
    if args.limit > 0:
        trips = trips[: args.limit]

    return {"ok": True, "action": "history", "count": len(trips), "trips": trips}


def cmd_config_show(store: ShoppingStore, _args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    return {"ok": True, "action": "config_show", "config": store.load_config()}


def cmd_config_set_default_store(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    if not args.store or not args.store.strip():
        raise ShoppingError("--store is required.", code="missing_argument")
    config = store.load_config()
    new_store = args.store.strip()
    config["default_store"] = new_store
    if normalize_text(new_store) not in {normalize_text(s) for s in config["stores"]}:
        config["stores"].insert(0, new_store)
    store.save_config(config)
    return {"ok": True, "action": "config_set_default_store", "config": config}


def cmd_config_set_aisles(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    cleaned = [a.strip() for a in args.aisles if a.strip()]
    if not cleaned:
        raise ShoppingError("Provide at least one --aisle.", code="missing_argument")
    config = store.load_config()
    config["aisles"] = cleaned
    store.save_config(config)
    active = store.load_list(sync_md=True)
    store.save_list(active, render_md=True)
    return {"ok": True, "action": "config_set_aisles", "config": config}


def cmd_config_set_stores(store: ShoppingStore, args: CLIArgs) -> JsonPayload:
    store.ensure_initialized()
    cleaned = [s.strip() for s in args.stores if s.strip()]
    if not cleaned:
        raise ShoppingError("Provide at least one --store.", code="missing_argument")
    config = store.load_config()
    config["stores"] = cleaned
    store.save_config(config)
    active = store.load_list(sync_md=True)
    store.save_list(active, render_md=True)
    return {"ok": True, "action": "config_set_stores", "config": config}


# ---------------------------------------------------------------------------
# Argument Parser (explicit flags only — no positional arguments)
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data-dir", default=argparse.SUPPRESS, help="Override ${BRAIN_SHOPPINGLIST_PATH} directory")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Output structured JSON")

    parser = argparse.ArgumentParser(
        prog="shopping.py",
        description="Deterministic CLI for managing a multi-store shopping list and learned product catalog.",
    )
    parser.add_argument("--data-dir", default=None, help="Override ${BRAIN_SHOPPINGLIST_PATH} directory")
    parser.add_argument("--json", action="store_true", default=False, help="Output structured JSON")

    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", parents=[common], help="Initialize shopping list data directory")
    p_init.set_defaults(handler=cmd_init)

    # lookup
    p_lookup = sub.add_parser("lookup", parents=[common], help="Look up one or more terms in the catalog")
    p_lookup.add_argument("--query", dest="queries", action="append", required=True, help="Product name or alias to look up (repeatable)")
    p_lookup.set_defaults(handler=cmd_lookup)

    # catalog
    p_cat = sub.add_parser("catalog", parents=[common], help="Manage habitual product catalog")
    cat_sub = p_cat.add_subparsers(dest="catalog_cmd", required=True)

    p_cat_add = cat_sub.add_parser("add", parents=[common], help="Add a product to the catalog")
    p_cat_add.add_argument("--name", required=True, help="Canonical product display name (e.g. 'Latte intero UHT 1L')")
    p_cat_add.add_argument("--id", help="Optional canonical slug id (auto-derived from --name if omitted)")
    p_cat_add.add_argument("--alias", dest="aliases", action="append", default=[], help="Alias (repeatable)")
    p_cat_add.add_argument("--ask-mode", choices=VALID_ASK_MODES, help="auto | variant | always-ask")
    p_cat_add.add_argument("--brand", help="Preferred brand (or 'indifferente')")
    p_cat_add.add_argument("--size", help="Package size/format (e.g. '1L', '400g', '500g')")
    p_cat_add.add_argument("--qty", help="Default quantity (e.g. 2, 0.5)")
    p_cat_add.add_argument("--unit", help="Quantity unit (default: pz)")
    p_cat_add.add_argument("--aisle", help="Store aisle/reparto (default: Altro; e.g. 'Latticini & Frigo')")
    p_cat_add.add_argument("--store", help="Preferred store (default from config.json)")
    p_cat_add.add_argument("--price", help="Estimated unit price in EUR (e.g. 1.89 or 1,89)")
    p_cat_add.add_argument("--price-unit", help="Unit the price refers to (default: same as --unit)")
    p_cat_add.add_argument("--url", dest="urls", action="append", default=[], help="Online shopping URL ('https://...' or 'Label=https://...', repeatable)")
    p_cat_add.add_argument("--variant", dest="variants", action="append", default=[], help="Known variant for product families (repeatable)")
    p_cat_add.add_argument("--notes", help="Optional notes")
    p_cat_add.set_defaults(handler=cmd_catalog_add)

    p_cat_upd = cat_sub.add_parser("update", parents=[common], help="Update an existing catalog product")
    p_cat_upd.add_argument("--item", required=True, help="Catalog id, name, or alias")
    p_cat_upd.add_argument("--name", help="New display name")
    p_cat_upd.add_argument("--ask-mode", choices=VALID_ASK_MODES, help="auto | variant | always-ask")
    p_cat_upd.add_argument("--brand", help="New preferred brand ('indifferente' or 'clear')")
    p_cat_upd.add_argument("--size", help="New package size ('clear' to empty)")
    p_cat_upd.add_argument("--qty", help="New default quantity")
    p_cat_upd.add_argument("--unit", help="New unit")
    p_cat_upd.add_argument("--aisle", help="New aisle/reparto")
    p_cat_upd.add_argument("--store", help="New default store")
    p_cat_upd.add_argument("--price", help="New estimated price ('clear' to remove)")
    p_cat_upd.add_argument("--price-unit", help="New price unit")
    p_cat_upd.add_argument("--notes", help="New notes ('clear' to remove)")
    p_cat_upd.add_argument("--add-alias", dest="add_aliases", action="append", default=[], help="Add alias (repeatable)")
    p_cat_upd.add_argument("--remove-alias", dest="remove_aliases", action="append", default=[], help="Remove alias (repeatable)")
    p_cat_upd.add_argument("--add-variant", dest="add_variants", action="append", default=[], help="Add variant (repeatable)")
    p_cat_upd.add_argument("--remove-variant", dest="remove_variants", action="append", default=[], help="Remove variant (repeatable)")
    p_cat_upd.add_argument("--url", dest="urls", action="append", default=[], help="Add/merge online URL (repeatable)")
    p_cat_upd.add_argument("--replace-urls", action="store_true", help="Replace existing URLs with --url values")
    p_cat_upd.add_argument("--remove-url", dest="remove_urls", action="append", default=[], help="Remove URL by exact URL or label (repeatable)")
    p_cat_upd.add_argument("--sync-active", action="store_true", help="Also update non-overridden active list entries")
    p_cat_upd.set_defaults(handler=cmd_catalog_update)

    p_cat_uadd = cat_sub.add_parser("url-add", parents=[common], help="Add one or more online URLs to a catalog item")
    p_cat_uadd.add_argument("--item", required=True, help="Catalog id, name, or alias")
    p_cat_uadd.add_argument("--url", dest="urls", action="append", required=True, help="URL ('https://...' or 'Label=https://...', repeatable)")
    p_cat_uadd.add_argument("--sync-active", action="store_true", help="Also add URL(s) to matching active list entries")
    p_cat_uadd.set_defaults(handler=cmd_catalog_url_add)

    p_cat_urem = cat_sub.add_parser("url-remove", parents=[common], help="Remove URL(s) from a catalog item")
    p_cat_urem.add_argument("--item", required=True, help="Catalog id, name, or alias")
    p_cat_urem.add_argument("--target", dest="targets", action="append", required=True, help="Exact URL or label to remove (repeatable)")
    p_cat_urem.add_argument("--sync-active", action="store_true", help="Also remove URL(s) from non-overridden active list entries")
    p_cat_urem.set_defaults(handler=cmd_catalog_url_remove)

    p_cat_get = cat_sub.add_parser("get", parents=[common], help="Inspect a catalog item")
    p_cat_get.add_argument("--item", required=True, help="Catalog id, name, or alias")
    p_cat_get.set_defaults(handler=cmd_catalog_get)

    p_cat_list = cat_sub.add_parser("list", parents=[common], help="List catalog items")
    p_cat_list.add_argument("--store", help="Filter by store")
    p_cat_list.add_argument("--aisle", help="Filter by aisle")
    p_cat_list.add_argument("--search", help="Substring search")
    p_cat_list.add_argument("--chat", action="store_true", help="Wrap Markdown link URLs in <...> to suppress Discord/Slack previews")
    p_cat_list.set_defaults(handler=cmd_catalog_list)

    p_cat_rem = cat_sub.add_parser("remove", parents=[common], help="Remove an item from the catalog")
    p_cat_rem.add_argument("--item", required=True, help="Catalog id, name, or alias")
    p_cat_rem.set_defaults(handler=cmd_catalog_remove)

    # list
    p_list = sub.add_parser("list", parents=[common], help="Manage the active shopping list")
    list_sub = p_list.add_subparsers(dest="list_cmd", required=True)

    p_ladd = list_sub.add_parser("add", parents=[common], help="Add an item to the active shopping list")
    p_ladd.add_argument("--item", help="Catalog id/alias (or display name with --one-off)")
    p_ladd.add_argument("--one-off", action="store_true", help="Add as an occasional item without saving to catalog")
    p_ladd.add_argument("--name", help="Display name (for --one-off or trip override)")
    p_ladd.add_argument("--variant", help="Variant (e.g. 'Rigatoni n.24' for pasta)")
    p_ladd.add_argument("--brand", help="Override brand for this trip")
    p_ladd.add_argument("--size", help="Override size for this trip")
    p_ladd.add_argument("--qty", help="Quantity for this trip")
    p_ladd.add_argument("--unit", help="Unit for this trip")
    p_ladd.add_argument("--aisle", help="Aisle/reparto")
    p_ladd.add_argument("--store", help="Store for this trip")
    p_ladd.add_argument("--price", help="Estimated price in EUR")
    p_ladd.add_argument("--price-unit", help="Unit the price refers to")
    p_ladd.add_argument("--url", dest="urls", action="append", default=[], help="Online URL (repeatable)")
    p_ladd.add_argument("--replace-urls", action="store_true", help="Replace catalog URLs for this trip")
    p_ladd.add_argument("--notes", help="Notes for this trip")
    p_ladd.add_argument("--override", action="store_true", help="Mark as one-time override of catalog default")
    p_ladd.add_argument("--increment", action="store_true", help="If already in list, increment quantity")
    p_ladd.add_argument("--set-qty", action="store_true", help="If already in list, replace quantity")
    p_ladd.set_defaults(handler=cmd_list_add)

    p_lupd = list_sub.add_parser("update", parents=[common], help="Update an active list entry")
    p_lupd.add_argument("--item", required=True, help="Active entry id, name, or catalog alias")
    p_lupd.add_argument("--filter-store", help="Narrow matching to a specific store")
    p_lupd.add_argument("--name", help="New display name")
    p_lupd.add_argument("--variant", help="New variant")
    p_lupd.add_argument("--brand", help="New brand")
    p_lupd.add_argument("--size", help="New size")
    p_lupd.add_argument("--qty", help="Set exact quantity")
    p_lupd.add_argument("--add-qty", help="Increment quantity by amount")
    p_lupd.add_argument("--unit", help="New unit")
    p_lupd.add_argument("--aisle", help="New aisle")
    p_lupd.add_argument("--store", help="Move entry to another store")
    p_lupd.add_argument("--price", help="Set price ('clear' to remove)")
    p_lupd.add_argument("--price-unit", help="Set price unit")
    p_lupd.add_argument("--notes", help="Set notes")
    p_lupd.add_argument("--url", dest="urls", action="append", default=[], help="Add/merge online URL (repeatable)")
    p_lupd.add_argument("--replace-urls", action="store_true", help="Replace existing URLs")
    p_lupd.add_argument("--remove-url", dest="remove_urls", action="append", default=[], help="Remove URL by exact URL or label (repeatable)")
    p_lupd.add_argument("--override", action="store_true", help="Mark entry as one-time override")
    p_lupd.add_argument("--sync-catalog", action="store_true", help="Also persist modified fields back to catalog")
    p_lupd.set_defaults(handler=cmd_list_update)

    p_lrem = list_sub.add_parser("remove", parents=[common], help="Remove item(s) from the active list")
    p_lrem.add_argument("--item", dest="items", action="append", required=True, help="Item to remove (repeatable)")
    p_lrem.add_argument("--store", help="Restrict match to a specific store")
    p_lrem.add_argument("--all-matches", action="store_true", help="Remove all matching entries if ambiguous")
    p_lrem.set_defaults(handler=cmd_list_remove)

    p_lchk = list_sub.add_parser("check", parents=[common], help="Check off item(s) on the active list")
    p_lchk.add_argument("--item", dest="items", action="append", required=True, help="Item to check off (repeatable)")
    p_lchk.add_argument("--store", help="Restrict match to a specific store")
    p_lchk.add_argument("--all-matches", action="store_true", help="Check off all matching entries if ambiguous")
    p_lchk.set_defaults(handler=cmd_list_check)

    p_luchk = list_sub.add_parser("uncheck", parents=[common], help="Uncheck item(s) on the active list")
    p_luchk.add_argument("--item", dest="items", action="append", required=True, help="Item to uncheck (repeatable)")
    p_luchk.add_argument("--store", help="Restrict match to a specific store")
    p_luchk.add_argument("--all-matches", action="store_true", help="Uncheck all matching entries if ambiguous")
    p_luchk.set_defaults(handler=cmd_list_uncheck)

    p_lshow = list_sub.add_parser("show", parents=[common], help="Show active list (with manual Markdown sync)")
    p_lshow.add_argument("--store", help="Filter by store")
    p_lshow.add_argument("--aisle", help="Filter by aisle")
    p_lshow.add_argument("--unchecked-only", action="store_true", help="Show only unchecked entries")
    p_lshow.add_argument("--chat", action="store_true", help="Wrap Markdown link URLs in <...> to suppress Discord/Slack previews")
    p_lshow.set_defaults(handler=cmd_list_show)

    p_lren = list_sub.add_parser("render", parents=[common], help="Sync checkboxes and re-render lista.md")
    p_lren.set_defaults(handler=cmd_list_render)

    # close
    p_close = sub.add_parser("close", parents=[common], help="Close shopping trip, archive bought items, keep excluded ones")
    p_close.add_argument("--except", dest="except_items", action="append", default=[], help="Item not bought / keep on list (repeatable)")
    p_close.add_argument("--store", help="Close only items for a specific store")
    p_close.add_argument("--checked-only", action="store_true", help="Only archive items already checked off (- [x])")
    p_close.add_argument("--notes", help="Optional trip note")
    p_close.add_argument("--date", help="Override trip date (YYYY-MM-DD)")
    p_close.set_defaults(handler=cmd_close)

    # history
    p_hist = sub.add_parser("history", parents=[common], help="Query completed shopping trips")
    p_hist.add_argument("--limit", type=int, default=10, help="Max trips to return (default: 10)")
    p_hist.add_argument("--item", help="Filter trips containing a given item")
    p_hist.add_argument("--store", help="Filter trips by store")
    p_hist.set_defaults(handler=cmd_history)

    # config
    p_cfg = sub.add_parser("config", parents=[common], help="Inspect or customize stores and aisles")
    cfg_sub = p_cfg.add_subparsers(dest="config_cmd", required=True)

    p_cfg_show = cfg_sub.add_parser("show", parents=[common], help="Show current config.json")
    p_cfg_show.set_defaults(handler=cmd_config_show)

    p_cfg_ds = cfg_sub.add_parser("set-default-store", parents=[common], help="Set default store")
    p_cfg_ds.add_argument("--store", required=True, help="Default store name")
    p_cfg_ds.set_defaults(handler=cmd_config_set_default_store)

    p_cfg_aisles = cfg_sub.add_parser("set-aisles", parents=[common], help="Set custom aisle order")
    p_cfg_aisles.add_argument("--aisle", dest="aisles", action="append", required=True, help="Aisle name in desired order (repeatable)")
    p_cfg_aisles.set_defaults(handler=cmd_config_set_aisles)

    p_cfg_stores = cfg_sub.add_parser("set-stores", parents=[common], help="Set custom store order")
    p_cfg_stores.add_argument("--store", dest="stores", action="append", required=True, help="Store name in desired order (repeatable)")
    p_cfg_stores.set_defaults(handler=cmd_config_set_stores)

    return parser


def print_human_output(result: JsonPayload) -> None:
    if result.get("action") in {"list_show", "catalog_list"} and isinstance(result.get("markdown"), str):
        print(cast(str, result["markdown"]), end="")
        return
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = CLIArgs()
    parser.parse_args(argv, namespace=args)

    try:
        data_dir = resolve_data_dir(args.data_dir)
        store = ShoppingStore(data_dir)
        if args.handler is None:
            raise ShoppingError("No command handler matched.", code="internal_error")
        result = args.handler(store, args)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        else:
            print_human_output(result)
        return 0
    except ShoppingError as err:
        print(f"Error [{err.code}]: {err.message}", file=sys.stderr)
        if args.json:
            payload: JsonPayload = {"ok": False, "error": err.message, "code": err.code}
            if err.details:
                payload["details"] = err.details
            print(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False))
        return 1
    except OSError as err:
        msg = f"Filesystem error: {err}"
        print(f"Error [io_error]: {msg}", file=sys.stderr)
        if args.json:
            print(json.dumps({"ok": False, "error": msg, "code": "io_error"}, ensure_ascii=False, indent=2, allow_nan=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
