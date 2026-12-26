#!/usr/bin/env python3
"""Unit tests for gas-process-updates/scripts/order_manager.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def _load_json_dict(path: Path) -> dict[str, object]:
    """Read a JSON object from disk with strict type narrowing."""
    raw: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise AssertionError(f"Expected JSON object in {path}, got {type(raw).__name__}")
    return {str(k): v for k, v in raw.items()}


def _load_json_list(path: Path) -> list[dict[str, object]]:
    """Read a JSON list of objects from disk with strict type narrowing."""
    raw: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise AssertionError(f"Expected JSON list in {path}, got {type(raw).__name__}")
    result: list[dict[str, object]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise AssertionError(f"Expected object item in {path}")
        result.append({str(k): v for k, v in item.items()})
    return result


class TestOrderManager(unittest.TestCase):
    """End-to-end CLI tests for GAS order management."""

    test_dir: tempfile.TemporaryDirectory[str]
    env: dict[str, str]
    script_path: Path
    ordini_dir: Path

    def setUp(self) -> None:
        self.test_dir = tempfile.TemporaryDirectory()
        # Use a minimal environment containing only os.defpath and BRAIN_ROOT_PATH.
        self.env = {
            "PATH": os.defpath,
            "BRAIN_ROOT_PATH": self.test_dir.name,
        }
        self.script_path = Path(__file__).resolve().parent / "order_manager.py"
        self.ordini_dir = Path(self.test_dir.name) / "ordini"

    def tearDown(self) -> None:
        self.test_dir.cleanup()

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        cmd = [sys.executable, str(self.script_path), *args]
        return subprocess.run(cmd, env=self.env, capture_output=True, text=True)

    def test_insert_upsert_and_delete(self) -> None:
        """Inserting the same supplier twice updates in place instead of duplicating."""
        order1 = {
            "Fornitore": "Azienda Agricola Rossi",
            "Data Chiusura": "2099-05-01",
            "Data Consegna": "2099-05-10",
            "Referente": "Mario",
        }
        res1 = self._run_cli("insert", "--data", json.dumps(order1))
        self.assertEqual(res1.returncode, 0, res1.stderr)
        self.assertIn("inserito", res1.stdout)

        # Upsert same supplier (different case) with updated closing date.
        order2 = {
            "Fornitore": "azienda agricola rossi",
            "Data Chiusura": "2099-05-05",
            "Note Operative": "Prorogato",
        }
        res2 = self._run_cli("insert", "--data", json.dumps(order2))
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertIn("aggiornato", res2.stdout)

        correnti = _load_json_dict(self.ordini_dir / "correnti.json")
        aperti = correnti["aperti"]
        self.assertIsInstance(aperti, list)
        assert isinstance(aperti, list)
        self.assertEqual(len(aperti), 1)
        merged = aperti[0]
        assert isinstance(merged, dict)
        self.assertEqual(merged["Data Chiusura"], "2099-05-05")
        self.assertEqual(merged["Referente"], "Mario")
        self.assertEqual(merged["Note Operative"], "Prorogato")

        # Delete by supplier name
        res_del = self._run_cli("delete", "--fornitore", "azienda agricola rossi")
        self.assertEqual(res_del.returncode, 0, res_del.stderr)
        correnti_after = _load_json_dict(self.ordini_dir / "correnti.json")
        self.assertEqual(correnti_after["aperti"], [])

    def test_archive_transitions_open_and_archives_past_only_iso(self) -> None:
        """Archive moves expired 'aperti' to 'chiusi_in_attesa_consegna' and archives past ISO deliveries."""
        self.ordini_dir.mkdir(parents=True, exist_ok=True)
        seed = {
            "aperti": [
                {
                    "Fornitore": "ExpiredClose",
                    "Data Chiusura": "2020-01-01",
                    "Data Consegna": "2099-01-10",
                },
                {
                    "Fornitore": "StillOpen",
                    "Data Chiusura": "2099-01-01",
                    "Data Consegna": "2099-01-10",
                },
            ],
            "chiusi_in_attesa_consegna": [
                {"Fornitore": "NonIsoDelivery", "Data Consegna": "05/09/2026"},
                {"Fornitore": "PastDelivery", "Data Consegna": "2020-01-02"},
                {"Fornitore": "FutureDelivery", "Data Consegna": "2099-02-01"},
            ],
            "problemi_segnalati": [],
        }
        (self.ordini_dir / "correnti.json").write_text(json.dumps(seed), encoding="utf-8")

        res = self._run_cli("archive")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Ignoring non-ISO", res.stderr)

        correnti = _load_json_dict(self.ordini_dir / "correnti.json")
        storico = _load_json_list(self.ordini_dir / "storico.json")

        aperti = correnti["aperti"]
        chiusi = correnti["chiusi_in_attesa_consegna"]
        assert isinstance(aperti, list) and isinstance(chiusi, list)

        self.assertEqual([o["Fornitore"] for o in aperti if isinstance(o, dict)], ["StillOpen"])
        self.assertEqual(
            [o["Fornitore"] for o in chiusi if isinstance(o, dict)],
            ["NonIsoDelivery", "FutureDelivery", "ExpiredClose"],
        )
        self.assertEqual([o["Fornitore"] for o in storico], ["PastDelivery"])


if __name__ == "__main__":
    unittest.main()
