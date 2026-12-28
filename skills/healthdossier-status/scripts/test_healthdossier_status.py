#!/usr/bin/env python3
"""Unit tests for healthdossier-status/scripts/healthdossier_status.py."""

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


def _as_dict(value: object) -> dict[str, object]:
    """Narrow a JSON value into a string-keyed dict."""
    if not isinstance(value, dict):
        raise AssertionError(f"Expected dict, got {type(value).__name__}")
    return {str(k): v for k, v in value.items()}


def _as_dict_list(value: object) -> list[dict[str, object]]:
    """Narrow a JSON value into a list of string-keyed dicts."""
    if not isinstance(value, list):
        raise AssertionError(f"Expected list, got {type(value).__name__}")
    result: list[dict[str, object]] = []
    for item in value:
        if not isinstance(item, dict):
            raise AssertionError(f"Expected dict element, got {type(item).__name__}")
        result.append({str(k): v for k, v in item.items()})
    return result


def _snapshot_tree(root: Path) -> dict[str, bytes]:
    """Capture every relative file path and its exact bytes under root."""
    snapshot: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            snapshot[path.relative_to(root).as_posix()] = path.read_bytes()
    return snapshot


class TestHealthDossierStatusCLI(unittest.TestCase):
    """End-to-end read-only tests for healthdossier_status.py."""

    tmp: tempfile.TemporaryDirectory[str]
    root: Path
    env: dict[str, str]
    script: str

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "healthdossier-brain"
        # Minimal explicit environment (never copy or leak host os.environ)
        self.env = {
            "PATH": os.defpath,
            "BRAIN_HEALTHRECORDS_PATH": str(self.root),
        }
        self.script = str(Path(__file__).resolve().parent / "healthdossier_status.py")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_cli(
        self,
        *args: str,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run healthdossier_status.py as a subprocess."""
        cmd = [sys.executable, self.script, *args]
        return subprocess.run(
            cmd,
            env=env if env is not None else self.env,
            capture_output=True,
            text=True,
        )

    def _seed_sample_brain(self) -> None:
        """Create a SCHEMA.md-compliant multi-person BRAIN fixture on disk."""
        (self.root / "mario-rossi" / "diario").mkdir(parents=True)
        (self.root / "mario-rossi" / "referti").mkdir(parents=True)
        (self.root / "anna-rossi" / "diario").mkdir(parents=True)
        (self.root / "anna-rossi" / "referti").mkdir(parents=True)

        (self.root / "SCHEMA.md").write_text(
            "---\nschema_version: 1\ndomain: healthdossier\nlanguage: it\n---\n\n# Schema\n",
            encoding="utf-8",
        )
        (self.root / "persone.md").write_text(
            "\n".join(
                [
                    "---",
                    "schema_version: 1",
                    "language: it",
                    "updated_at: 2026-12-28T10:00:00",
                    "---",
                    "",
                    "# Registro Persone",
                    "",
                    "<!-- table:people -->",
                    "| Slug | Nome | Alias | Relazione | Data di Nascita | Medico | Note |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
                    "| anna-rossi | Anna Rossi | mamma, madre | madre | 1952-09-03 | Dr. Verdi | |",
                    "| mario-rossi | Mario Rossi | io | io | 1980-05-12 | Dr. Bianchi | |",
                    "<!-- /table:people -->",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        # Mario's clinical state
        (self.root / "mario-rossi" / "stato_attuale.md").write_text(
            "\n".join(
                [
                    "---",
                    "schema_version: 1",
                    "person_slug: mario-rossi",
                    "name: Mario Rossi",
                    "language: it",
                    "updated_at: 2026-12-28T10:00:00",
                    "---",
                    "",
                    "# Stato Clinico Attuale — Mario Rossi",
                    "",
                    "## Biometria e Tratti Immutabili",
                    "<!-- section:biometrics -->",
                    "- **Allergie:** Pollini primaverili _(agg. 2025-04-10)_ — [Fonte](diario/2025.md#20250410-allergia)",
                    "<!-- /section:biometrics -->",
                    "",
                    "## Parametri Vitali Attuali",
                    "<!-- section:vitals -->",
                    "- **Peso:** 74 kg _(agg. 2026-12-01)_ — [Fonte](diario/2026.md#20261201-peso)",
                    "<!-- /section:vitals -->",
                    "",
                    "## Patologie e Diagnosi Attive",
                    "<!-- section:diagnoses -->",
                    "- **Miopia lieve:** -1.25 OO _(agg. 2026-12-20)_ — [Fonte](referti/20261220-oculista.summary.md)",
                    "<!-- /section:diagnoses -->",
                    "",
                    "## Terapie e Trattamenti Attivi",
                    "<!-- section:therapies_active -->",
                    "| ID | Farmaco / Trattamento | Tipo | Posologia / Frequenza | Inizio | Fonte | Note |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
                    "| T-001 | Vitamina D | integratore | 2000 UI al giorno | 2026-10-01 | diario/2026.md#20261001-vitd | Invernale |",
                    "<!-- /section:therapies_active -->",
                    "",
                    "## Terapie e Trattamenti Conclusi",
                    "<!-- section:therapies_stopped -->",
                    "| ID | Farmaco / Trattamento | Tipo | Posologia / Frequenza | Inizio | Fine | Motivo / Note | Fonte |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
                    "| T-002 | Ibuprofene | farmaco | 400 mg al bisogno | 2026-06-01 | 2026-06-05 | Risoluzione dolore | diario/2026.md#20260605-stop |",
                    "<!-- /section:therapies_stopped -->",
                    "",
                    "## Anamnesi Patologica Remota",
                    "<!-- section:history -->",
                    "_Nessuna voce registrata._",
                    "<!-- /section:history -->",
                    "",
                    "## Fattori di Rischio e Stile di Vita",
                    "<!-- section:lifestyle -->",
                    "- **Fumo:** Non fumatore _(agg. 2025-01-01)_ — [Fonte](diario/2025.md#20250101-init)",
                    "<!-- /section:lifestyle -->",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        # Mario's pendings
        (self.root / "mario-rossi" / "pendenze.md").write_text(
            "\n".join(
                [
                    "---",
                    "schema_version: 1",
                    "person_slug: mario-rossi",
                    "name: Mario Rossi",
                    "language: it",
                    "updated_at: 2026-12-28T10:00:00",
                    "---",
                    "",
                    "# Pendenze e Scadenze — Mario Rossi",
                    "",
                    "## Pendenze Aperte",
                    "<!-- section:pending_open -->",
                    "| ID | Stato | Visita / Attività | Finestra | Data Target | Fonte | Note |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
                    "| P-001 | da-prenotare | Visita oculistica di controllo | Entro 6 mesi | 2027-06-20 | referti/20261220-oculista.summary.md | Portare occhiali |",
                    "<!-- /section:pending_open -->",
                    "",
                    "## Completate / Annullate",
                    "<!-- section:pending_closed -->",
                    "| ID | Stato | Visita / Attività | Finestra | Data Target | Fonte | Note |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
                    "| P-000 | completata | Emocromo annuale | 2026-07-15 | 2026-07-15 | referti/20260715-emocromo.summary.md | Tutto regolare |",
                    "<!-- /section:pending_closed -->",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        # Mario's diary across two years (2024 historical + 2026 recent)
        (self.root / "mario-rossi" / "diario" / "2024.md").write_text(
            "\n".join(
                [
                    "---",
                    "schema_version: 1",
                    "person_slug: mario-rossi",
                    "name: Mario Rossi",
                    "year: 2024",
                    "language: it",
                    "---",
                    "",
                    "<!-- entries:start -->",
                    "",
                    '<a id="20241110-febbre"></a>',
                    "## 2024-11-10 — Febbre per due settimane",
                    "- **ID:** `20241110-febbre`",
                    "- **Tipo:** `sintomo`",
                    "- **Registrato il:** `2026-12-28T10:00:00`",
                    "- **Fonte / Referto:** Nota riportata dall'utente",
                    "- **Sintesi:** Episodio febbrile durato due settimane, poi risolto senza strascichi.",
                    "- **Nota originale:** «Due anni fa ho avuto due settimane di febbre»",
                    "- **Azioni / Seguito:** Nessuna",
                    "",
                    "---",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        (self.root / "mario-rossi" / "diario" / "2026.md").write_text(
            "\n".join(
                [
                    "---",
                    "schema_version: 1",
                    "person_slug: mario-rossi",
                    "name: Mario Rossi",
                    "year: 2026",
                    "language: it",
                    "---",
                    "",
                    "<!-- entries:start -->",
                    "",
                    '<a id="20261220-oculista"></a>',
                    "## 2026-12-20 — Visita Oculistica",
                    "- **ID:** `20261220-oculista`",
                    "- **Tipo:** `referto`",
                    "- **Tipo referto:** `visita-oculistica`",
                    "- **Registrato il:** `2026-12-20T18:00:00`",
                    "- **Fonte / Referto:** [Sintesi](../referti/20261220-oculista.summary.md)",
                    "- **Sintesi:** Miopia lieve stabile, controllo tra 6 mesi.",
                    "- **Azioni / Seguito:** Prenotare controllo entro 6 mesi",
                    "",
                    "---",
                    "",
                ]
            ),
            encoding="utf-8",
        )

        # Mario's report summary
        (self.root / "mario-rossi" / "referti" / "20261220-oculista.summary.md").write_text(
            "---\nreport_type: visita-oculistica\nexam_date: 2026-12-20\n---\n\n# Visita Oculistica\n- Visus: 10/10 con correzione\n",
            encoding="utf-8",
        )
        (self.root / "mario-rossi" / "referti" / "20261220-oculista.pdf").write_bytes(b"%PDF-1.4 mock")

        # Anna's minimal state + overdue pending
        (self.root / "anna-rossi" / "stato_attuale.md").write_text(
            "\n".join(
                [
                    "---",
                    "schema_version: 1",
                    "person_slug: anna-rossi",
                    "name: Anna Rossi",
                    "language: it",
                    "updated_at: 2026-12-28T10:00:00",
                    "---",
                    "",
                    "## Terapie e Trattamenti Attivi",
                    "<!-- section:therapies_active -->",
                    "| ID | Farmaco / Trattamento | Tipo | Posologia / Frequenza | Inizio | Fonte | Note |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
                    "| T-001 | Eutirox | farmaco | 50 mcg al mattino | 2024-01-10 | diario/2024.md#init | Cronica |",
                    "<!-- /section:therapies_active -->",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        (self.root / "anna-rossi" / "pendenze.md").write_text(
            "\n".join(
                [
                    "---",
                    "schema_version: 1",
                    "person_slug: anna-rossi",
                    "name: Anna Rossi",
                    "language: it",
                    "updated_at: 2026-12-28T10:00:00",
                    "---",
                    "",
                    "## Pendenze Aperte",
                    "<!-- section:pending_open -->",
                    "| ID | Stato | Visita / Attività | Finestra | Data Target | Fonte | Note |",
                    "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
                    "| P-001 | prenotata | Analisi TSH tiroide | 2025-02-01 | 2025-02-01 | diario/2025.md#tsh | A digiuno |",
                    "<!-- /section:pending_open -->",
                    "",
                ]
            ),
            encoding="utf-8",
        )

    def test_missing_env_or_uninitialized_dir_fails_without_creating_files(self) -> None:
        """Missing env var or non-existent BRAIN fails gracefully without touching disk."""
        res_env = self.run_cli("people", env={"PATH": os.defpath})
        self.assertNotEqual(res_env.returncode, 0)
        self.assertIn("BRAIN_HEALTHRECORDS_PATH", res_env.stderr)

        res_missing = self.run_cli("people")
        self.assertNotEqual(res_missing.returncode, 0)
        self.assertIn("does not exist", res_missing.stderr)
        self.assertFalse(self.root.exists())

    def test_people_resolution_and_ambiguity_blocking(self) -> None:
        """Resolve exact aliases cleanly and block ambiguous shared surnames."""
        self._seed_sample_brain()

        res_people = self.run_cli("people")
        self.assertEqual(res_people.returncode, 0, res_people.stderr)
        pdata = _parse_json_object(res_people.stdout)
        self.assertEqual(pdata["people_count"], 2)
        self.assertTrue(_as_dict(pdata["schema"])["compatible"])

        res_exact = self.run_cli("resolve", "--query", "mamma")
        self.assertEqual(res_exact.returncode, 0, res_exact.stderr)
        self.assertEqual(_as_dict(_parse_json_object(res_exact.stdout)["person"])["slug"], "anna-rossi")

        res_amb = self.run_cli("resolve", "--query", "Rossi")
        self.assertEqual(res_amb.returncode, 0, res_amb.stderr)
        self.assertEqual(_parse_json_object(res_amb.stdout)["status"], "ambiguous")

        res_blocked = self.run_cli("status", "--person", "Rossi")
        self.assertNotEqual(res_blocked.returncode, 0)
        self.assertIn("Ambiguous person reference", res_blocked.stderr)

    def test_full_status_diary_reports_family_and_strict_readonly(self) -> None:
        """All query commands return accurate structured data and never modify the BRAIN."""
        self._seed_sample_brain()
        before_snapshot = _snapshot_tree(self.root)

        # Single-person complete status including stopped therapies & closed pendings
        res_st = self.run_cli("status", "--person", "io", "--include-stopped", "--include-closed")
        self.assertEqual(res_st.returncode, 0, res_st.stderr)
        st = _parse_json_object(res_st.stdout)
        self.assertEqual(_as_dict(st["person"])["slug"], "mario-rossi")
        self.assertEqual(len(_as_dict_list(st["therapies_active"])), 1)
        self.assertEqual(len(_as_dict_list(st["therapies_stopped"])), 1)
        self.assertEqual(len(_as_dict_list(st["open_pendings"])), 1)
        self.assertEqual(len(_as_dict_list(st["closed_pendings"])), 1)
        self.assertEqual(st["diary_total_count"], 2)

        # Cross-year diary keyword search finds 2024 resolved fever
        res_diary = self.run_cli("diary", "--person", "io", "--query", "febbre")
        self.assertEqual(res_diary.returncode, 0, res_diary.stderr)
        diary_data = _parse_json_object(res_diary.stdout)
        self.assertEqual(diary_data["total"], 1)
        self.assertEqual(_as_dict_list(diary_data["entries"])[0]["event_date"], "2024-11-10")

        # Report listing, report-type filtering, summary reading, and traversal protection
        res_reps = self.run_cli("reports", "--person", "io", "--report-type", "visita-oculistica")
        self.assertEqual(res_reps.returncode, 0, res_reps.stderr)
        self.assertEqual(_parse_json_object(res_reps.stdout)["count"], 2)

        res_read = self.run_cli("reports", "--person", "io", "--read", "20261220-oculista.summary.md")
        self.assertEqual(res_read.returncode, 0, res_read.stderr)
        self.assertIn("Visus: 10/10", str(_parse_json_object(res_read.stdout)["content"]))

        res_trav = self.run_cli("reports", "--person", "io", "--read", "../../persone.md")
        self.assertNotEqual(res_trav.returncode, 0)
        self.assertIn("Invalid --read path", res_trav.stderr)

        res_bin = self.run_cli("reports", "--person", "io", "--read", "20261220-oculista.pdf")
        self.assertNotEqual(res_bin.returncode, 0)
        self.assertIn("*.summary.md", res_bin.stderr)

        # Family-wide overview sorts overdue Anna before Mario
        res_fam = self.run_cli("family")
        self.assertEqual(res_fam.returncode, 0, res_fam.stderr)
        fam = _parse_json_object(res_fam.stdout)
        self.assertEqual(fam["people_count"], 2)
        open_p = _as_dict_list(fam["open_pendings"])
        self.assertEqual(len(open_p), 2)
        self.assertEqual(open_p[0]["person_slug"], "anna-rossi")
        self.assertTrue(open_p[0]["overdue"])
        self.assertEqual(open_p[1]["person_slug"], "mario-rossi")

        # Strict read-only invariant: BRAIN is byte-for-byte identical after all commands
        after_snapshot = _snapshot_tree(self.root)
        self.assertEqual(before_snapshot, after_snapshot)


if __name__ == "__main__":
    unittest.main()
