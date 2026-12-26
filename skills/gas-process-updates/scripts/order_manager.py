#!/usr/bin/env python3
"""Deterministic CLI order manager for the GAS knowledge base (BRAIN).

Reads and updates active (`correnti.json`) and archived (`storico.json`) order
files under `${BRAIN_ROOT_PATH}/ordini` using only the Python standard library.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import json
import os
import sys
from typing import Final, Literal, TypedDict
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# Name of the required environment variable pointing to the BRAIN root folder.
BRAIN_ROOT_ENV_VAR: Final[str] = "BRAIN_ROOT_PATH"
# Timezone used to evaluate GAS order deadlines consistently across cron runs.
ROME_TIMEZONE_NAME: Final[str] = "Europe/Rome"
# Number of days ahead considered an impending ("prossime") deadline.
UPCOMING_DEADLINE_DAYS: Final[int] = 3

OrderRecord = dict[str, object]
SectionKey = Literal["aperti", "chiusi_in_attesa_consegna", "problemi_segnalati"]


class CorrentiData(TypedDict):
    """Schema for `${BRAIN_ROOT_PATH}/ordini/correnti.json`."""

    aperti: list[OrderRecord]
    chiusi_in_attesa_consegna: list[OrderRecord]
    problemi_segnalati: list[OrderRecord]


class DeadlineItem(TypedDict):
    """Single impending or same-day deadline entry."""

    Fornitore: str
    Tipo: str
    Data: str


class DeadlinesReport(TypedDict):
    """JSON output structure for the `check` command."""

    oggi: list[DeadlineItem]
    prossime: list[DeadlineItem]


class OrderArgs(argparse.Namespace):
    """Typed CLI arguments parsed by argparse."""

    action: Literal["insert", "archive", "delete", "check"]
    data: str | None = None
    fornitore: str | None = None


def _get_ordini_paths() -> tuple[str, str]:
    """Resolve `correnti.json` and `storico.json` paths from `BRAIN_ROOT_PATH`.

    Raises:
        RuntimeError: If `BRAIN_ROOT_PATH` is unset, blank, or unexpanded.
    """
    brain_root = (os.environ.get(BRAIN_ROOT_ENV_VAR) or "").strip()
    if not brain_root or "${" in brain_root:
        raise RuntimeError(
            f"Environment variable '{BRAIN_ROOT_ENV_VAR}' is not set or is empty. "
            "Please configure it before running order_manager.py."
        )
    ordini_dir = os.path.join(brain_root, "ordini")
    return (
        os.path.join(ordini_dir, "correnti.json"),
        os.path.join(ordini_dir, "storico.json"),
    )


def _today_rome() -> date:
    """Return today's date in the Europe/Rome timezone (CET/CEST).

    Falls back to the system local date with a warning on stderr only if the
    host environment lacks timezone database files.
    """
    try:
        return datetime.now(ZoneInfo(ROME_TIMEZONE_NAME)).date()
    except ZoneInfoNotFoundError:
        print(
            f"Warning: timezone '{ROME_TIMEZONE_NAME}' unavailable; "
            "falling back to local system date.",
            file=sys.stderr,
        )
        return datetime.now().date()


def load_json(path: str, default: object = None) -> object:
    """Load JSON content from `path`, returning `default` if the file is absent.

    Never swallows JSON corruption errors so callers cannot accidentally
    overwrite damaged BRAIN files with empty structures.

    Raises:
        ValueError: If the file exists but contains invalid JSON.
        OSError: If the file cannot be read due to filesystem/permission errors.
    """
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as handle:
            loaded: object = json.load(handle)
            return loaded
    except FileNotFoundError:
        # Handle race condition if file disappeared between exists() and open().
        return default
    except json.JSONDecodeError as exc:
        raise ValueError(f"Corrupted JSON in '{path}': {exc}") from exc
    except OSError as exc:
        raise OSError(f"Unable to read '{path}': {exc}") from exc


def _as_order_list(raw: object, section_name: str, source_path: str) -> list[OrderRecord]:
    """Validate and normalize a JSON array of order dictionaries."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError(
            f"Expected a JSON list for '{section_name}' in '{source_path}', "
            f"got {type(raw).__name__}."
        )
    result: list[OrderRecord] = []
    for item in raw:
        if isinstance(item, dict):
            result.append({str(k): v for k, v in item.items()})
    return result


def _load_correnti(correnti_file: str) -> CorrentiData:
    """Load and validate active orders from `correnti.json`."""
    raw = load_json(correnti_file)
    if raw is None:
        return {"aperti": [], "chiusi_in_attesa_consegna": [], "problemi_segnalati": []}
    if not isinstance(raw, dict):
        raise ValueError(
            f"Expected a JSON object in '{correnti_file}', got {type(raw).__name__}."
        )
    return {
        "aperti": _as_order_list(raw.get("aperti"), "aperti", correnti_file),
        "chiusi_in_attesa_consegna": _as_order_list(
            raw.get("chiusi_in_attesa_consegna"),
            "chiusi_in_attesa_consegna",
            correnti_file,
        ),
        "problemi_segnalati": _as_order_list(
            raw.get("problemi_segnalati"),
            "problemi_segnalati",
            correnti_file,
        ),
    }


def _load_storico(storico_file: str) -> list[OrderRecord]:
    """Load and validate archived orders from `storico.json`."""
    raw = load_json(storico_file)
    return _as_order_list(raw, "root", storico_file)


def save_json(path: str, data: object) -> None:
    """Persist JSON data to `path`, creating parent directories when needed."""
    try:
        parent_dir = os.path.dirname(path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
    except OSError as exc:
        raise OSError(f"Unable to write '{path}': {exc}") from exc


def insert_order(order_data: OrderRecord) -> str:
    """Insert or update (upsert) an order record in the `'aperti'` section of `correnti.json`."""
    correnti_file, _ = _get_ordini_paths()
    correnti = _load_correnti(correnti_file)
    fornitore_raw = order_data.get("Fornitore")
    fornitore_key = fornitore_raw.strip().casefold() if isinstance(fornitore_raw, str) else ""

    # Deduplicate by supplier name (case-insensitive) inside 'aperti', updating in place.
    if fornitore_key:
        for idx, existing in enumerate(correnti["aperti"]):
            existing_name = existing.get("Fornitore")
            if isinstance(existing_name, str) and existing_name.strip().casefold() == fornitore_key:
                merged: OrderRecord = {**existing, **order_data}
                correnti["aperti"][idx] = merged
                save_json(correnti_file, correnti)
                return f"Ordine per '{order_data.get('Fornitore')}' aggiornato con successo in 'aperti'."

    correnti["aperti"].append(order_data)
    save_json(correnti_file, correnti)
    return f"Ordine per '{order_data.get('Fornitore')}' inserito con successo in 'aperti'."


def archive_expired() -> str:
    """Transition expired `'aperti'` orders and archive past `'chiusi_in_attesa_consegna'` orders."""
    correnti_file, storico_file = _get_ordini_paths()
    correnti = _load_correnti(correnti_file)
    storico = _load_storico(storico_file)

    today_date = _today_rome()
    today_str = today_date.isoformat()

    # Step 1: Move open orders whose validated ISO 'Data Chiusura' is strictly before today
    # into 'chiusi_in_attesa_consegna'.
    still_open: list[OrderRecord] = []
    newly_closed: list[OrderRecord] = []
    for order in correnti["aperti"]:
        close_date = order.get("Data Chiusura")
        parsed_close: date | None = None
        if isinstance(close_date, str):
            stripped_close = close_date.strip()
            if stripped_close and stripped_close != "Da definire":
                try:
                    parsed_close = date.fromisoformat(stripped_close)
                except ValueError:
                    print(
                        f"Warning: Ignoring non-ISO 'Data Chiusura' value '{close_date}' "
                        f"for supplier '{order.get('Fornitore', 'UNKNOWN')}'.",
                        file=sys.stderr,
                    )
        if parsed_close is not None and parsed_close < today_date:
            newly_closed.append(order)
        else:
            still_open.append(order)

    if newly_closed:
        correnti["aperti"] = still_open
        correnti["chiusi_in_attesa_consegna"].extend(newly_closed)

    # Step 2: Archive waiting-for-delivery orders whose validated ISO 'Data Consegna' is strictly before today.
    new_chiusi: list[OrderRecord] = []
    to_archive: list[OrderRecord] = []
    for order in correnti["chiusi_in_attesa_consegna"]:
        delivery_date = order.get("Data Consegna")
        parsed_delivery: date | None = None
        if isinstance(delivery_date, str):
            stripped_date = delivery_date.strip()
            if stripped_date and stripped_date != "Da definire":
                try:
                    parsed_delivery = date.fromisoformat(stripped_date)
                except ValueError:
                    print(
                        f"Warning: Ignoring non-ISO 'Data Consegna' value '{delivery_date}' "
                        f"for supplier '{order.get('Fornitore', 'UNKNOWN')}'.",
                        file=sys.stderr,
                    )
        if parsed_delivery is not None and parsed_delivery < today_date:
            to_archive.append(order)
        else:
            new_chiusi.append(order)

    if to_archive or newly_closed:
        correnti["chiusi_in_attesa_consegna"] = new_chiusi
        if to_archive:
            storico.extend(to_archive)
            # Save storico before correnti so archived orders are never lost on write failure.
            save_json(storico_file, storico)
        save_json(correnti_file, correnti)
        messages: list[str] = []
        if newly_closed:
            messages.append(
                f"Spostati {len(newly_closed)} ordini chiusi in 'chiusi_in_attesa_consegna'."
            )
        if to_archive:
            messages.append(
                f"Storicizzati {len(to_archive)} ordini (consegna precedente al {today_str})."
            )
        return " ".join(messages)
    return "Nessun ordine scaduto da aggiornare o storicizzare."


def delete_order(fornitore: str) -> str:
    """Delete active orders matching `fornitore` without archiving them."""
    correnti_file, _ = _get_ordini_paths()
    correnti = _load_correnti(correnti_file)
    deleted_count = 0
    sections: tuple[SectionKey, ...] = (
        "aperti",
        "chiusi_in_attesa_consegna",
        "problemi_segnalati",
    )
    for section in sections:
        initial_len = len(correnti[section])
        correnti[section] = [
            order for order in correnti[section] if order.get("Fornitore") != fornitore
        ]
        deleted_count += initial_len - len(correnti[section])

    if deleted_count > 0:
        save_json(correnti_file, correnti)
        return f"Eliminati {deleted_count} ordini per il fornitore '{fornitore}'."
    return f"Nessun ordine trovato per il fornitore '{fornitore}' nelle sezioni correnti."


def check_deadlines() -> str:
    """Return a JSON report of orders with closing or delivery dates today or soon."""
    correnti_file, _ = _get_ordini_paths()
    correnti = _load_correnti(correnti_file)
    today_date = _today_rome()
    today_str = today_date.isoformat()

    deadlines: DeadlinesReport = {"oggi": [], "prossime": []}

    active_sections: tuple[Literal["aperti", "chiusi_in_attesa_consegna"], ...] = (
        "aperti",
        "chiusi_in_attesa_consegna",
    )
    for section in active_sections:
        for order in correnti[section]:
            dates: dict[str, object] = {
                "Chiusura": order.get("Data Chiusura"),
                "Consegna": order.get("Data Consegna"),
            }
            fornitore = str(order.get("Fornitore", ""))
            for label, date_val in dates.items():
                if not isinstance(date_val, str) or not date_val or date_val == "Da definire":
                    continue
                if date_val == today_str:
                    deadlines["oggi"].append(
                        {"Fornitore": fornitore, "Tipo": label, "Data": date_val}
                    )
                elif date_val > today_str:
                    try:
                        # Include deadlines falling within the next UPCOMING_DEADLINE_DAYS calendar days.
                        target_date = date.fromisoformat(date_val)
                        delta_days = (target_date - today_date).days
                        if 0 < delta_days <= UPCOMING_DEADLINE_DAYS:
                            deadlines["prossime"].append(
                                {"Fornitore": fornitore, "Tipo": label, "Data": date_val}
                            )
                    except ValueError:
                        # Ignore non-ISO date placeholders (e.g., free-text notes).
                        continue

    return json.dumps(deadlines, indent=2, ensure_ascii=False)


def main() -> None:
    """Parse CLI arguments and dispatch the requested order management action."""
    parser = argparse.ArgumentParser(description="Manage active and archived orders for GAS.")
    subparsers = parser.add_subparsers(dest="action", required=True, help="Action to perform")

    # insert subcommand
    parser_insert = subparsers.add_parser("insert", help="Insert a new order")
    parser_insert.add_argument("--data", required=True, help="Order JSON data string")

    # archive subcommand
    subparsers.add_parser("archive", help="Archive expired orders")

    # delete subcommand
    parser_delete = subparsers.add_parser("delete", help="Delete an order by supplier name")
    parser_delete.add_argument("--fornitore", required=True, help="Name of the supplier to delete")

    # check subcommand
    subparsers.add_parser("check", help="Check for impending deadlines")

    args = parser.parse_args(namespace=OrderArgs())

    try:
        if args.action == "insert":
            if args.data is None:
                raise ValueError("--data is required for 'insert'.")
            raw_order: object = json.loads(args.data)
            if not isinstance(raw_order, dict):
                raise ValueError("--data must be a JSON object.")
            order_data: OrderRecord = {str(k): v for k, v in raw_order.items()}
            print(insert_order(order_data))
        elif args.action == "archive":
            print(archive_expired())
        elif args.action == "delete":
            if args.fornitore is None:
                raise ValueError("--fornitore is required for 'delete'.")
            print(delete_order(args.fornitore))
        elif args.action == "check":
            print(check_deadlines())
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
