#!/usr/bin/env python3
"""Unit tests for healthdossier-ingest/scripts/healthdossier.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def _parse_json_object(raw: str) -> dict[str, object]:
    """Parse stdout JSON and verify the root value is a JSON object."""
    loaded: object = json.loads(raw)
    if not isinstance(loaded, dict):
        raise AssertionError(f"Expected JSON object, got {type(loaded).__name__}")
    return {str(k): v for k, v in loaded.items()}


def _as_dict_list(value: object) -> list[dict[str, object]]:
    """Safely narrow a JSON value into a list of string-keyed dicts."""
    if not isinstance(value, list):
        raise AssertionError(f"Expected list, got {type(value).__name__}")
    result: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict):
            raise AssertionError(f"Expected dict element, got {type(item).__name__}")
        result.append({str(k): v for k, v in item.items()})
    return result


def _as_dict(value: object) -> dict[str, object]:
    """Safely narrow a JSON value into a string-keyed dict."""
    if not isinstance(value, dict):
        raise AssertionError(f"Expected dict, got {type(value).__name__}")
    return {str(k): v for k, v in value.items()}


class TestHealthDossierCLI(unittest.TestCase):
    """End-to-end tests exercising healthdossier.py in an isolated temp workspace."""

    tmp: tempfile.TemporaryDirectory[str]
    root: Path
    env: dict[str, str]
    script: str

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "healthdossier"
        # Minimal explicit environment (never copy or leak host os.environ)
        self.env = {
            "PATH": os.defpath,
            "BRAIN_HEALTHRECORDS_PATH": str(self.root),
        }
        self.script = str(Path(__file__).resolve().parent / "healthdossier.py")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(
        self,
        *args: str,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run healthdossier.py as a subprocess and return CompletedProcess."""
        cmd = [sys.executable, self.script, *args]
        return subprocess.run(
            cmd,
            env=env if env is not None else self.env,
            capture_output=True,
            text=True,
        )

    def test_missing_env_var_fails_gracefully(self) -> None:
        """Missing BRAIN_HEALTHRECORDS_PATH must exit non-zero with clear stderr."""
        res = self.run_cli("init", env={"PATH": os.defpath})
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("BRAIN_HEALTHRECORDS_PATH", res.stderr)

    def test_init_and_multi_person_resolution_and_ambiguity(self) -> None:
        """Register multiple family members, resolve aliases, and block ambiguous queries."""
        res_init = self.run_cli("init", "--lang", "it")
        self.assertEqual(res_init.returncode, 0, res_init.stderr)
        self.assertTrue((self.root / "persone.md").is_file())
        self.assertTrue((self.root / "SCHEMA.md").is_file())
        self.assertIn("schema_version: 1", (self.root / "SCHEMA.md").read_text(encoding="utf-8"))
        self.assertTrue((self.root / "tipi_referto" / "analisi-sangue.md").is_file())
        self.assertTrue((self.root / "tipi_referto" / "visita-specialistica.md").is_file())
        self.assertTrue((self.root / "tipi_referto" / "diagnostica-immagini.md").is_file())

        # Add two people sharing the same surname to test ambiguity
        res_p1 = self.run_cli(
            "person", "add",
            "--name", "Mario Rossi",
            "--alias", "io",
            "--alias", "papà",
            "--relation", "io",
            "--birth-date", "1980-05-12",
            "--doctor", "Dr. Bianchi",
        )
        self.assertEqual(res_p1.returncode, 0, res_p1.stderr)
        self.assertTrue((self.root / "mario-rossi" / "stato_attuale.md").is_file())
        self.assertTrue((self.root / "mario-rossi" / "pendenze.md").is_file())
        self.assertTrue((self.root / "mario-rossi" / "ingest.jsonl").is_file())

        # Duplicate alias across people must be rejected
        res_dup_alias = self.run_cli(
            "person", "add",
            "--name", "Anna Rossi",
            "--alias", "io",
        )
        self.assertNotEqual(res_dup_alias.returncode, 0)
        self.assertIn("already assigned", res_dup_alias.stderr)

        res_p2 = self.run_cli(
            "person", "add",
            "--name", "Anna Rossi",
            "--alias", "mamma",
            "--relation", "madre",
            "--birth-date", "1952-09-03",
        )
        self.assertEqual(res_p2.returncode, 0, res_p2.stderr)

        # Exact alias resolution works
        res_exact = self.run_cli("person", "resolve", "--query", "mamma")
        self.assertEqual(res_exact.returncode, 0, res_exact.stderr)
        data_exact = _parse_json_object(res_exact.stdout)
        self.assertEqual(data_exact["status"], "exact")
        self.assertEqual(_as_dict(data_exact["person"])["slug"], "anna-rossi")

        # Ambiguous surname returns ambiguous and blocks write commands
        res_amb = self.run_cli("person", "resolve", "--query", "Rossi")
        self.assertEqual(res_amb.returncode, 0, res_amb.stderr)
        data_amb = _parse_json_object(res_amb.stdout)
        self.assertEqual(data_amb["status"], "ambiguous")
        self.assertEqual(len(_as_dict_list(data_amb["candidates"])), 2)

        res_blocked_log = self.run_cli(
            "log", "add",
            "--person", "Rossi",
            "--title", "Mal di testa",
            "--summary", "Lieve cefalea serale",
        )
        self.assertNotEqual(res_blocked_log.returncode, 0)
        self.assertIn("Ambiguous person reference", res_blocked_log.stderr)

        # Update person aliases and verify discrepancy detection for stray folder
        res_upd = self.run_cli(
            "person", "update",
            "--person", "anna-rossi",
            "--add-alias", "madre",
            "--doctor", "Dr. Verdi",
        )
        self.assertEqual(res_upd.returncode, 0, res_upd.stderr)
        (self.root / "stray-folder").mkdir()
        res_list = self.run_cli("person", "list")
        self.assertEqual(res_list.returncode, 0, res_list.stderr)
        discrepancies = _as_dict(_parse_json_object(res_list.stdout)["discrepancies"])
        self.assertEqual(discrepancies["unregistered_folders"], ["stray-folder"])

    def test_append_only_yearly_diary_historical_events_and_search(self) -> None:
        """Historical episodes route to diario/YYYY.md, never alter past entries, and are searchable."""
        self.assertEqual(
            self.run_cli("person", "add", "--name", "Luca Bianchi", "--alias", "luca").returncode,
            0,
        )

        # Historical resolved fever from 2024
        res_old = self.run_cli(
            "log", "add",
            "--person", "luca",
            "--date", "2024-11-10",
            "--title", "Febbre per due settimane",
            "--type", "sintomo",
            "--summary", "Episodio febbrile durato due settimane, poi risolto senza conseguenze.",
            "--raw-note", "2 anni fa ha avuto 2 settimane di febbre e poi gli è passata",
            "--source-type", "voice-note",
        )
        self.assertEqual(res_old.returncode, 0, res_old.stderr)
        old_data = _parse_json_object(res_old.stdout)
        old_entry = _as_dict(old_data["entry"])
        self.assertEqual(old_entry["diary_file"], "diario/2024.md")

        diary_2024 = self.root / "luca-bianchi" / "diario" / "2024.md"
        self.assertTrue(diary_2024.is_file())
        snapshot_before = diary_2024.read_text(encoding="utf-8")

        # Add a second entry in the same year and verify the original entry text stayed intact
        res_2024_later = self.run_cli(
            "log", "add",
            "--person", "luca",
            "--date", "2024-12-01",
            "--title", "Controllo post-febbre",
            "--type", "visita",
            "--summary", "Visita dal medico curante: tutto nella norma.",
        )
        self.assertEqual(res_2024_later.returncode, 0, res_2024_later.stderr)
        content_after = diary_2024.read_text(encoding="utf-8")
        # Original entry block must still be preserved verbatim inside 2024.md
        self.assertIn("2 anni fa ha avuto 2 settimane di febbre e poi gli è passata", content_after)
        self.assertIn(str(old_entry["entry_id"]), content_after)
        # Reverse chronological ordering: 2024-12-01 appears before 2024-11-10
        self.assertLess(content_after.index("2024-12-01"), content_after.index("2024-11-10"))
        self.assertNotEqual(snapshot_before, content_after)

        # Add an amendment entry in 2026 referencing the 2024 entry
        res_amend = self.run_cli(
            "log", "add",
            "--person", "luca",
            "--date", "2026-12-28",
            "--title", "Precisazione episodio febbre 2024",
            "--type", "rettifica",
            "--summary", "La febbre del 2024 era arrivata fino a 38.8°C.",
            "--amends", str(old_entry["entry_id"]),
        )
        self.assertEqual(res_amend.returncode, 0, res_amend.stderr)
        self.assertTrue((self.root / "luca-bianchi" / "diario" / "2026.md").is_file())

        # Search across years finds both entries mentioning "febbre"
        res_search = self.run_cli("log", "search", "--person", "luca", "--query", "febbre")
        self.assertEqual(res_search.returncode, 0, res_search.stderr)
        search_data = _parse_json_object(res_search.stdout)
        self.assertEqual(search_data["count"], 3)

        # Audit log contains all 3 immutable entries
        res_audit = self.run_cli("audit", "list", "--person", "luca")
        self.assertEqual(res_audit.returncode, 0, res_audit.stderr)
        audit_data = _parse_json_object(res_audit.stdout)
        self.assertEqual(audit_data["total"], 3)

    def test_report_save_collisions_and_amendment(self) -> None:
        """Reports copy raw files with SHA-256, create .summary.md, handle collisions & -AMENDED."""
        self.assertEqual(
            self.run_cli("person", "add", "--name", "Sofia Verdi").returncode,
            0,
        )
        dummy_pdf = Path(self.tmp.name) / "emocromo.pdf"
        dummy_pdf.write_bytes(b"%PDF-1.4 dummy lab report content")

        summary_md = (
            "---\n"
            "report_type: analisi-sangue\n"
            "exam_date: 2026-07-15\n"
            "---\n\n"
            "# Sintesi: Emocromo Completo (2026-07-15)\n"
            "- **Struttura:** Laboratorio San Matteo\n\n"
            "| Parametro | Valore | Unità | Riferimento | Stato |\n"
            "| :--- | :--- | :--- | :--- | :--- |\n"
            "| Emoglobina | 13.8 | g/dL | 12.0 - 16.0 | NORMALE |\n"
        )

        # Unknown report-type must be rejected before saving
        res_unknown = self.run_cli(
            "report", "save",
            "--person", "sofia-verdi",
            "--report-type", "tipo-inesistente",
            "--date", "2026-07-15",
            "--title", "Emocromo Completo",
            "--summary-text", summary_md,
            "--diary-summary", "Tentativo con tipo sconosciuto.",
        )
        self.assertNotEqual(res_unknown.returncode, 0)
        self.assertIn("Unknown --report-type", res_unknown.stderr)

        res1 = self.run_cli(
            "report", "save",
            "--person", "sofia-verdi",
            "--report-type", "analisi-sangue",
            "--date", "2026-07-15",
            "--title", "Emocromo Completo",
            "--report-name", "emocromo",
            "--source-file", str(dummy_pdf),
            "--summary-text", summary_md,
            "--diary-summary", "Emocromo nella norma, emoglobina 13.8 g/dL.",
        )
        self.assertEqual(res1.returncode, 0, res1.stderr)
        d1 = _parse_json_object(res1.stdout)
        self.assertEqual(d1["report_type"], "analisi-sangue")
        self.assertEqual(d1["report_rel"], "referti/20260715-emocromo.pdf")
        self.assertEqual(d1["summary_rel"], "referti/20260715-emocromo.summary.md")
        self.assertEqual(len(str(d1["sha256"])), 64)

        # Second report with same date & slug gets -2 suffix
        res2 = self.run_cli(
            "report", "save",
            "--person", "sofia-verdi",
            "--report-type", "analisi-sangue",
            "--date", "2026-07-15",
            "--title", "Emocromo Completo",
            "--report-name", "emocromo",
            "--source-file", str(dummy_pdf),
            "--summary-text", summary_md,
            "--diary-summary", "Seconda copia emocromo.",
        )
        self.assertEqual(res2.returncode, 0, res2.stderr)
        d2 = _parse_json_object(res2.stdout)
        self.assertEqual(d2["report_rel"], "referti/20260715-emocromo-2.pdf")

        # Amended report gets -AMENDED suffix without deleting originals
        res3 = self.run_cli(
            "report", "save",
            "--person", "sofia-verdi",
            "--report-type", "analisi-sangue",
            "--date", "2026-07-15",
            "--title", "Emocromo Completo",
            "--report-name", "emocromo",
            "--source-file", str(dummy_pdf),
            "--summary-text", summary_md,
            "--diary-summary", "Referto rettificato dal laboratorio.",
            "--amended",
            "--amends", str(_as_dict(d1["diary_entry"])["entry_id"]),
        )
        self.assertEqual(res3.returncode, 0, res3.stderr)
        d3 = _parse_json_object(res3.stdout)
        self.assertEqual(d3["report_rel"], "referti/20260715-emocromo-AMENDED.pdf")

        # List reports shows all 6 files (3 raw + 3 summaries) and filters cleanly by type
        res_list = self.run_cli("report", "list", "--person", "sofia-verdi", "--report-type", "analisi-sangue")
        self.assertEqual(res_list.returncode, 0, res_list.stderr)
        self.assertEqual(_parse_json_object(res_list.stdout)["count"], 6)

    def test_pendings_within_months_family_overview_and_completion(self) -> None:
        """Pending items calculate relative months accurately, query across family, and complete cleanly."""
        self.assertEqual(
            self.run_cli("person", "add", "--name", "Marco Neri", "--alias", "io").returncode,
            0,
        )
        self.assertEqual(
            self.run_cli("person", "add", "--name", "Elena Neri", "--alias", "mamma").returncode,
            0,
        )

        # Eye exam to schedule within 6 months from 2026-08-31 -> clamps cleanly to 2027-02-28
        res_p1 = self.run_cli(
            "pending", "add",
            "--person", "io",
            "--title", "Visita oculistica di controllo",
            "--within-months", "6",
            "--reference-date", "2026-08-31",
            "--source", "diario/2026.md#20260831-oculista",
            "--notes", "Portare vecchi occhiali",
        )
        self.assertEqual(res_p1.returncode, 0, res_p1.stderr)
        p1 = _as_dict(_parse_json_object(res_p1.stdout)["item"])
        self.assertEqual(p1["id"], "P-001")
        self.assertEqual(p1["target_date"], "2027-02-28")
        self.assertEqual(p1["status"], "to-schedule")

        # Overdue pending for mamma
        res_p2 = self.run_cli(
            "pending", "add",
            "--person", "mamma",
            "--title", "Analisi tiroide TSH",
            "--status", "prenotata",
            "--due-date", "2025-01-15",
            "--source", "diario/2025.md#20250101-endocrinologo",
        )
        self.assertEqual(res_p2.returncode, 0, res_p2.stderr)
        p2 = _as_dict(_parse_json_object(res_p2.stdout)["item"])
        self.assertTrue(p2["overdue"])

        # Family-wide pending list returns both sorted by target date
        res_all = self.run_cli("pending", "list", "--all-people")
        self.assertEqual(res_all.returncode, 0, res_all.stderr)
        all_items = _as_dict_list(_parse_json_object(res_all.stdout)["items"])
        self.assertEqual(len(all_items), 2)
        self.assertEqual(all_items[0]["person_slug"], "elena-neri")
        self.assertEqual(all_items[1]["person_slug"], "marco-neri")

        # Update status of P-001 to scheduled, then complete P-001 for mamma
        res_upd = self.run_cli(
            "pending", "update",
            "--person", "io",
            "--id", "P-001",
            "--status", "prenotata",
            "--due-date", "2027-02-10",
        )
        self.assertEqual(res_upd.returncode, 0, res_upd.stderr)
        self.assertEqual(_as_dict(_parse_json_object(res_upd.stdout)["item"])["status"], "scheduled")

        res_comp = self.run_cli(
            "pending", "complete",
            "--person", "mamma",
            "--id", "P-001",
            "--completed-date", "2026-12-20",
            "--outcome", "TSH nella norma",
        )
        self.assertEqual(res_comp.returncode, 0, res_comp.stderr)

        # Open family list now has only Marco's item; --include-closed has both
        res_open = self.run_cli("pending", "list", "--all-people")
        self.assertEqual(_parse_json_object(res_open.stdout)["count"], 1)
        res_incl = self.run_cli("pending", "list", "--all-people", "--include-closed")
        self.assertEqual(_parse_json_object(res_incl.stdout)["count"], 2)

    def test_therapies_state_facts_and_overview(self) -> None:
        """Manage active/discontinued therapies, traceable facts, and consolidated overviews."""
        self.assertEqual(
            self.run_cli("person", "add", "--name", "Giulia Conti", "--alias", "giulia").returncode,
            0,
        )

        # Add active therapy & treatment
        res_t1 = self.run_cli(
            "therapy", "add",
            "--person", "giulia",
            "--name", "Eutirox",
            "--kind", "farmaco",
            "--dosage", "50 mcg ogni mattina",
            "--started", "2026-01-10",
            "--source", "referti/20260110-endocrinologo.summary.md",
        )
        self.assertEqual(res_t1.returncode, 0, res_t1.stderr)
        self.assertEqual(_as_dict(_parse_json_object(res_t1.stdout)["therapy"])["id"], "T-001")

        res_t2 = self.run_cli(
            "therapy", "add",
            "--person", "giulia",
            "--name", "Fisioterapia spalla",
            "--kind", "trattamento",
            "--dosage", "2 sedute a settimana",
            "--started", "2026-05-01",
            "--source", "diario/2026.md#20260501-ortopedico",
        )
        self.assertEqual(res_t2.returncode, 0, res_t2.stderr)

        # Stop T-002
        res_stop = self.run_cli(
            "therapy", "stop",
            "--person", "giulia",
            "--id", "T-002",
            "--stopped", "2026-06-30",
            "--reason", "Ciclo completato con recupero completo",
        )
        self.assertEqual(res_stop.returncode, 0, res_stop.stderr)

        # Active list has 1, include-stopped has 2
        res_tl = self.run_cli("therapy", "list", "--person", "giulia")
        self.assertEqual(_parse_json_object(res_tl.stdout)["count"], 1)
        res_tl_all = self.run_cli("therapy", "list", "--person", "giulia", "--include-stopped")
        self.assertEqual(_parse_json_object(res_tl_all.stdout)["count"], 2)

        # Add and replace traceable clinical facts
        res_f1 = self.run_cli(
            "state", "add-fact",
            "--person", "giulia",
            "--section", "vitals",
            "--label", "Peso",
            "--value", "62 kg",
            "--date", "2026-01-15",
            "--source", "diario/2026.md#20260115-peso",
        )
        self.assertEqual(res_f1.returncode, 0, res_f1.stderr)

        res_f2 = self.run_cli(
            "state", "add-fact",
            "--person", "giulia",
            "--section", "vitals",
            "--label", "Peso",
            "--value", "60.5 kg",
            "--date", "2026-06-15",
            "--source", "diario/2026.md#20260615-peso",
            "--replace-label",
        )
        self.assertEqual(res_f2.returncode, 0, res_f2.stderr)
        self.assertEqual(_parse_json_object(res_f2.stdout)["status"], "updated")

        # Show state verifies single updated weight fact
        res_show = self.run_cli("state", "show", "--person", "giulia")
        self.assertEqual(res_show.returncode, 0, res_show.stderr)
        facts = _as_dict(_parse_json_object(res_show.stdout)["facts"])
        vitals = _as_dict_list(facts["vitals"])
        self.assertEqual(len(vitals), 1)
        self.assertEqual(vitals[0]["value"], "60.5 kg")

        # Remove fact
        res_rem = self.run_cli(
            "state", "remove-fact",
            "--person", "giulia",
            "--section", "vitals",
            "--label", "Peso",
        )
        self.assertEqual(res_rem.returncode, 0, res_rem.stderr)

        # Single-person and all-people overview
        res_ov = self.run_cli("overview", "--person", "giulia")
        self.assertEqual(res_ov.returncode, 0, res_ov.stderr)
        self.assertEqual(len(_as_dict_list(_parse_json_object(res_ov.stdout)["active_therapies"])), 1)

        res_ov_all = self.run_cli("overview", "--all-people")
        self.assertEqual(res_ov_all.returncode, 0, res_ov_all.stderr)
        self.assertEqual(_parse_json_object(res_ov_all.stdout)["people_count"], 1)

    def test_english_localization_and_inheritance(self) -> None:
        """English init propagates localized headings and labels to newly added profiles."""
        self.assertEqual(self.run_cli("init", "--lang", "en").returncode, 0)
        res_add = self.run_cli("person", "add", "--name", "Jane Doe", "--alias", "jane")
        self.assertEqual(res_add.returncode, 0, res_add.stderr)

        state_md = (self.root / "jane-doe" / "stato_attuale.md").read_text(encoding="utf-8")
        self.assertIn("# Current Clinical State — Jane Doe", state_md)
        self.assertIn("language: en", state_md)

        res_p = self.run_cli(
            "pending", "add",
            "--person", "jane",
            "--title", "Annual eye exam",
            "--within-months", "6",
            "--reference-date", "2026-01-15",
            "--source", "diario/2026.md#20260115-checkup",
        )
        self.assertEqual(res_p.returncode, 0, res_p.stderr)
        item = _as_dict(_parse_json_object(res_p.stdout)["item"])
        self.assertIn("Within 6 months", str(item["window"]))
        self.assertEqual(item["target_date"], "2026-07-15")

    def test_lazy_loaded_report_types_onboarding_and_override(self) -> None:
        """Built-in report types resolve cleanly; new types can be onboarded into tipi_referto/."""
        self.assertEqual(
            self.run_cli("person", "add", "--name", "Paolo Rossi", "--alias", "io").returncode,
            0,
        )

        # Built-in catalog includes analisi-sangue, visita-specialistica, diagnostica-immagini
        res_list = self.run_cli("report-type", "list")
        self.assertEqual(res_list.returncode, 0, res_list.stderr)
        list_data = _parse_json_object(res_list.stdout)
        slugs = [str(rt["slug"]) for rt in _as_dict_list(list_data["report_types"])]
        self.assertIn("analisi-sangue", slugs)
        self.assertIn("visita-specialistica", slugs)
        self.assertIn("diagnostica-immagini", slugs)

        # Known alias resolves cleanly
        res_known = self.run_cli("report-type", "resolve", "--query", "emocromo")
        self.assertEqual(res_known.returncode, 0, res_known.stderr)
        known_data = _parse_json_object(res_known.stdout)
        self.assertTrue(known_data["is_known"])
        self.assertEqual(_as_dict(known_data["report_type"])["slug"], "analisi-sangue")

        # Unknown type is detected as not_found
        res_new = self.run_cli("report-type", "resolve", "--query", "visita-oculistica")
        self.assertEqual(res_new.returncode, 0, res_new.stderr)
        new_data = _parse_json_object(res_new.stdout)
        self.assertFalse(new_data["is_known"])
        self.assertEqual(new_data["status"], "not_found")

        # Create custom rule in tipi_referto/ after user confirmation
        custom_rules = (
            "# Regole di Estrazione: Visita Oculistica\n\n"
            "## Campi obbligatori\n"
            "- Visus OD / OS\n"
            "- Pressione intraoculare (tono) OD / OS\n"
            "- Fondo oculare e prescrizione lenti\n"
        )
        res_create = self.run_cli(
            "report-type", "create",
            "--slug", "visita-oculistica",
            "--title", "Visita Oculistica",
            "--alias", "oculista",
            "--alias", "esame-vista",
            "--rules-text", custom_rules,
        )
        self.assertEqual(res_create.returncode, 0, res_create.stderr)
        self.assertTrue((self.root / "tipi_referto" / "visita-oculistica.md").is_file())

        # person list must NOT treat tipi_referto/ as an unregistered person folder
        res_plist = self.run_cli("person", "list")
        self.assertEqual(res_plist.returncode, 0, res_plist.stderr)
        discrepancies = _as_dict(_parse_json_object(res_plist.stdout)["discrepancies"])
        self.assertEqual(discrepancies["unregistered_folders"], [])

        # Resolve by new alias and lazy-load full rules via report-type show
        res_res_oc = self.run_cli("report-type", "resolve", "--query", "oculista")
        self.assertEqual(res_res_oc.returncode, 0, res_res_oc.stderr)
        self.assertEqual(
            _as_dict(_parse_json_object(res_res_oc.stdout)["report_type"])["slug"],
            "visita-oculistica",
        )

        res_show = self.run_cli("report-type", "show", "--type", "visita-oculistica")
        self.assertEqual(res_show.returncode, 0, res_show.stderr)
        self.assertIn("Visus OD / OS", str(_parse_json_object(res_show.stdout)["rules_markdown"]))

        # Now report save succeeds with the newly registered report type
        res_save = self.run_cli(
            "report", "save",
            "--person", "io",
            "--report-type", "visita-oculistica",
            "--date", "2026-12-20",
            "--title", "Visita Oculistica Annuale",
            "--summary-text", "---\nreport_type: visita-oculistica\n---\n# Visita Oculistica\n- Visus: 10/10 OO",
            "--diary-summary", "Visus 10/10, pressione oculare nella norma.",
        )
        self.assertEqual(res_save.returncode, 0, res_save.stderr)
        self.assertEqual(_parse_json_object(res_save.stdout)["report_type"], "visita-oculistica")

        # Modifying an existing BRAIN schema without --overwrite must be blocked
        res_block_ov = self.run_cli(
            "report-type", "create",
            "--slug", "analisi-sangue",
            "--title", "Analisi Sangue Personalizzate",
            "--alias", "emocromo",
            "--rules-text", "# Custom override rules\n- Include ferritina always",
        )
        self.assertNotEqual(res_block_ov.returncode, 0)
        self.assertIn("--overwrite", res_block_ov.stderr)

        # Passing --overwrite updates the canonical BRAIN schema in tipi_referto/
        res_override = self.run_cli(
            "report-type", "create",
            "--slug", "analisi-sangue",
            "--title", "Analisi Sangue Personalizzate",
            "--alias", "emocromo",
            "--rules-text", "# Custom override rules\n- Include ferritina always",
            "--overwrite",
        )
        self.assertEqual(res_override.returncode, 0, res_override.stderr)
        res_show_ov = self.run_cli("report-type", "show", "--type", "analisi-sangue")
        self.assertEqual(res_show_ov.returncode, 0, res_show_ov.stderr)
        ov_data = _parse_json_object(res_show_ov.stdout)
        self.assertEqual(_as_dict(ov_data["report_type"])["source"], "brain")
        self.assertIn("ferritina", str(ov_data["rules_markdown"]))


if __name__ == "__main__":
    unittest.main()
