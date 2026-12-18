#!/usr/bin/env python3
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
import sys
from typing import Final, Literal, TypedDict

# Path assoluti basati sulla configurazione del GAS
BRAIN_PATH: Final[str] = os.path.expandvars("${BRAIN_ROOT_PATH}/ordini")
CORRENTI_FILE: Final[str] = os.path.join(BRAIN_PATH, "correnti.json")
STORICO_FILE: Final[str] = os.path.join(BRAIN_PATH, "storico.json")

OrderRecord = dict[str, object]
SectionKey = Literal["aperti", "chiusi_in_attesa_consegna", "problemi_segnalati"]


class CorrentiData(TypedDict):
    aperti: list[OrderRecord]
    chiusi_in_attesa_consegna: list[OrderRecord]
    problemi_segnalati: list[OrderRecord]


class DeadlineItem(TypedDict):
    Fornitore: str
    Tipo: str
    Data: str


class DeadlinesReport(TypedDict):
    oggi: list[DeadlineItem]
    prossime: list[DeadlineItem]


class OrderArgs(argparse.Namespace):
    action: Literal["insert", "archive", "delete", "check"]
    data: str
    fornitore: str


def load_json(path: str, default: object = None) -> object:
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            loaded: object = json.load(f)
            return loaded
    except (json.JSONDecodeError, FileNotFoundError):
        return default


def _as_order_list(raw: object) -> list[OrderRecord]:
    if not isinstance(raw, list):
        return []
    result: list[OrderRecord] = []
    for item in raw:
        if isinstance(item, dict):
            result.append({str(k): v for k, v in item.items()})
    return result


def _load_correnti() -> CorrentiData:
    raw = load_json(CORRENTI_FILE)
    if not isinstance(raw, dict):
        return {"aperti": [], "chiusi_in_attesa_consegna": [], "problemi_segnalati": []}
    return {
        "aperti": _as_order_list(raw.get("aperti")),
        "chiusi_in_attesa_consegna": _as_order_list(raw.get("chiusi_in_attesa_consegna")),
        "problemi_segnalati": _as_order_list(raw.get("problemi_segnalati")),
    }


def _load_storico() -> list[OrderRecord]:
    return _as_order_list(load_json(STORICO_FILE))


def save_json(path: str, data: object) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def insert_order(order_data: OrderRecord) -> str:
    """Inserisce un nuovo ordine nella sezione 'aperti'."""
    correnti = _load_correnti()
    correnti["aperti"].append(order_data)
    save_json(CORRENTI_FILE, correnti)
    return f"Ordine per '{order_data.get('Fornitore')}' inserito con successo in 'aperti'."


def archive_expired() -> str:
    """Sposta gli ordini con Data Consegna passata dallo stato corrente allo storico."""
    correnti = _load_correnti()
    storico = _load_storico()

    today = datetime.now().strftime("%Y-%m-%d")
    new_chiusi: list[OrderRecord] = []
    to_archive: list[OrderRecord] = []

    # Gli ordini in attesa di consegna vengono archiviati se la data è passata
    for order in correnti["chiusi_in_attesa_consegna"]:
        delivery_date = order.get("Data Consegna")
        if isinstance(delivery_date, str) and delivery_date and delivery_date < today:
            to_archive.append(order)
        else:
            new_chiusi.append(order)

    if to_archive:
        correnti["chiusi_in_attesa_consegna"] = new_chiusi
        storico.extend(to_archive)
        save_json(CORRENTI_FILE, correnti)
        save_json(STORICO_FILE, storico)
        return f"Storicizzati {len(to_archive)} ordini (consegna precedente al {today})."
    return "Nessun ordine scaduto da storicizzare."


def delete_order(fornitore: str) -> str:
    """Elimina un ordine corrente per un determinato fornitore senza storicizzarlo."""
    correnti = _load_correnti()
    deleted_count = 0
    sections: tuple[SectionKey, ...] = ("aperti", "chiusi_in_attesa_consegna", "problemi_segnalati")
    for section in sections:
        initial_len = len(correnti[section])
        correnti[section] = [o for o in correnti[section] if o.get("Fornitore") != fornitore]
        deleted_count += initial_len - len(correnti[section])

    if deleted_count > 0:
        save_json(CORRENTI_FILE, correnti)
        return f"Eliminati {deleted_count} ordini per il fornitore '{fornitore}'."
    return f"Nessun ordine trovato per il fornitore '{fornitore}' nelle sezioni correnti."


def check_deadlines() -> str:
    """Ritorna un dizionario con gli ordini che hanno scadenze (chiusura o consegna) oggi o domani."""
    correnti = _load_correnti()
    today = datetime.now().strftime("%Y-%m-%d")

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
                if date_val == today:
                    deadlines["oggi"].append({"Fornitore": fornitore, "Tipo": label, "Data": date_val})
                elif date_val > today:
                    try:
                        # Inseriamo solo le scadenze imminenti (es. nei prossimi 3 giorni)
                        delta = (datetime.strptime(date_val, "%Y-%m-%d") - datetime.now()).days
                        if delta <= 3:
                            deadlines["prossime"].append({"Fornitore": fornitore, "Tipo": label, "Data": date_val})
                    except ValueError:
                        continue

    return json.dumps(deadlines, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage active and archived orders for GAS.")
    subparsers = parser.add_subparsers(dest="action", required=True, help="Action to perform")

    # insert
    parser_insert = subparsers.add_parser("insert", help="Insert a new order")
    parser_insert.add_argument("--data", required=True, help="Order JSON data string")

    # archive
    subparsers.add_parser("archive", help="Archive expired orders")

    # delete
    parser_delete = subparsers.add_parser("delete", help="Delete an order by supplier name")
    parser_delete.add_argument("--fornitore", required=True, help="Name of the supplier to delete")

    # check
    subparsers.add_parser("check", help="Check for impending deadlines")

    args = parser.parse_args(namespace=OrderArgs())

    try:
        if args.action == "insert":
            raw_order: object = json.loads(args.data)
            if not isinstance(raw_order, dict):
                raise ValueError("--data must be a JSON object.")
            order_data: OrderRecord = {str(k): v for k, v in raw_order.items()}
            print(insert_order(order_data))
        elif args.action == "archive":
            print(archive_expired())
        elif args.action == "delete":
            print(delete_order(args.fornitore))
        elif args.action == "check":
            print(check_deadlines())
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
