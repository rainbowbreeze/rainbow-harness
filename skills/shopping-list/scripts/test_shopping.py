#!/usr/bin/env python3
"""Unit tests for skills/shopping-list/scripts/shopping.py (stdlib unittest only)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Final, cast


SCRIPT_PATH: Final[Path] = Path(__file__).resolve().parent / "shopping.py"
JsonObject = dict[str, object]


def as_dict(value: object) -> JsonObject:
    if not isinstance(value, dict):
        raise AssertionError(f"Expected dict, got {type(value).__name__}: {value!r}")
    return cast(JsonObject, value)


def as_list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise AssertionError(f"Expected list, got {type(value).__name__}: {value!r}")
    return cast(list[object], value)


class ShoppingCLITestCase(unittest.TestCase):
    tmpdir: tempfile.TemporaryDirectory[str]
    data_dir: Path

    def setUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmpdir.name) / "shopping_data"

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def run_cli(
        self,
        *args: str,
        use_env: bool = True,
        expect_ok: bool = True,
    ) -> tuple[int, JsonObject, str]:
        cmd: list[str] = [sys.executable, str(SCRIPT_PATH), *args]
        env: dict[str, str] = {"PATH": os.defpath}
        if use_env:
            env["BRAIN_SHOPPINGLIST_PATH"] = str(self.data_dir)

        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
        payload: JsonObject
        if proc.stdout.strip():
            payload = as_dict(json.loads(proc.stdout))
        else:
            payload = {}

        if expect_ok:
            self.assertEqual(proc.returncode, 0, f"CLI failed ({proc.returncode}): {proc.stdout} {proc.stderr}")
            self.assertTrue(payload.get("ok"), f"Expected ok=True, got: {payload}")
        else:
            self.assertNotEqual(proc.returncode, 0, f"Expected failure, got success: {payload}")
            self.assertFalse(bool(payload.get("ok", False)))
            self.assertTrue(proc.stderr.strip(), "Expected human-readable error message on stderr")
        return proc.returncode, payload, proc.stderr

    def seed_basic_catalog(self) -> None:
        self.run_cli("init", "--json")
        self.run_cli(
            "catalog", "add",
            "--name", "Latte intero UHT 1L",
            "--id", "latte",
            "--alias", "latte",
            "--alias", "cartone di latte",
            "--brand", "Granarolo",
            "--size", "1L",
            "--unit", "pz",
            "--aisle", "Latticini & Frigo",
            "--store", "Supermercato",
            "--price", "1,89",
            "--url", "Esselunga=https://www.esselungaacasa.it/latte-granarolo",
            "--url", "https://www.amazon.it/dp/B00LATTE",
            "--notes", "Lunga conservazione",
            "--json",
        )
        self.run_cli(
            "catalog", "add",
            "--name", "Sottilette Classiche",
            "--id", "sottilette",
            "--alias", "sottilette",
            "--alias", "fette di formaggio",
            "--brand", "Kraft",
            "--size", "400g",
            "--aisle", "Latticini & Frigo",
            "--store", "Supermercato",
            "--price", "€2.43",
            "--json",
        )
        self.run_cli(
            "catalog", "add",
            "--name", "Pasta di semola",
            "--id", "pasta",
            "--alias", "pasta",
            "--ask-mode", "variant",
            "--brand", "De Cecco",
            "--size", "500g",
            "--aisle", "Dispensa",
            "--store", "Supermercato",
            "--price", "1.35",
            "--variant", "Spaghetti n.12",
            "--variant", "Rigatoni n.24",
            "--variant", "Mezze Maniche",
            "--json",
        )
        self.run_cli(
            "catalog", "add",
            "--name", "Carta igienica",
            "--id", "carta-igienica",
            "--alias", "carta igienica",
            "--brand", "indifferente",
            "--size", "4 rotoli",
            "--aisle", "Casa & Igiene",
            "--store", "Supermercato",
            "--json",
        )

    def test_missing_data_dir_fails_cleanly_to_stderr(self) -> None:
        _, payload, stderr = self.run_cli("init", "--json", use_env=False, expect_ok=False)
        self.assertEqual(payload["code"], "missing_data_dir")
        self.assertIn("BRAIN_SHOPPINGLIST_PATH", stderr)

    def test_global_flags_work_before_and_after_subcommand(self) -> None:
        _, res1, _ = self.run_cli("--data-dir", str(self.data_dir), "--json", "init", use_env=False)
        self.assertTrue(res1["ok"])
        _, res2, _ = self.run_cli("config", "show", "--data-dir", str(self.data_dir), "--json", use_env=False)
        cfg = as_dict(res2["config"])
        self.assertEqual(cfg["default_store"], "Supermercato")

    def test_catalog_price_and_multiple_urls(self) -> None:
        self.seed_basic_catalog()
        _, res, _ = self.run_cli("catalog", "get", "--item", "latte", "--json")
        item = as_dict(res["item"])
        self.assertEqual(item["price"], 1.89)
        self.assertEqual(item["price_unit"], "pz")
        self.assertNotIn("default_qty", item)
        urls = as_list(item["urls"])
        self.assertEqual(len(urls), 2)
        self.assertEqual(urls[0], {"label": "Esselunga", "url": "https://www.esselungaacasa.it/latte-granarolo"})
        self.assertEqual(urls[1], {"label": "Amazon", "url": "https://www.amazon.it/dp/B00LATTE"})

        self.run_cli("list", "add", "--item", "latte", "--qty", "2", "--json")
        _, uadd, _ = self.run_cli(
            "catalog", "url-add",
            "--item", "latte",
            "--url", "Carrefour=https://www.carrefour.it/latte-granarolo",
            "--sync-active",
            "--json",
        )
        self.assertEqual(len(as_list(as_dict(uadd["item"])["urls"])), 3)
        self.assertEqual(as_list(uadd["synced_active_entries"]), ["latte__supermercato"])

        md = (self.data_dir / "lista.md").read_text(encoding="utf-8")
        self.assertIn("[Esselunga](https://www.esselungaacasa.it/latte-granarolo)", md)
        self.assertIn("[Amazon](https://www.amazon.it/dp/B00LATTE)", md)
        self.assertIn("[Carrefour](https://www.carrefour.it/latte-granarolo)", md)
        self.assertIn("~€1,89/pz (€3,78)", md)

        _, chat_show, _ = self.run_cli("list", "show", "--chat", "--json")
        chat_md = str(chat_show["markdown"])
        self.assertIn("[Esselunga](<https://www.esselungaacasa.it/latte-granarolo>)", chat_md)
        self.assertIn("[Amazon](<https://www.amazon.it/dp/B00LATTE>)", chat_md)

        _, urem, _ = self.run_cli(
            "catalog", "url-remove", "--item", "latte", "--target", "Amazon", "--sync-active", "--json"
        )
        self.assertEqual(urem["removed"], 1)
        self.assertEqual(len(as_list(as_dict(urem["item"])["urls"])), 2)
        self.assertEqual(as_list(urem["synced_active_entries"]), ["latte__supermercato"])
        md_after_rem = (self.data_dir / "lista.md").read_text(encoding="utf-8")
        self.assertNotIn("B00LATTE", md_after_rem)

        _, bad_url, _ = self.run_cli(
            "catalog", "url-add", "--item", "latte", "--url", "not-a-url", "--json", expect_ok=False
        )
        self.assertEqual(bad_url["code"], "invalid_url")
        _, bad_price, _ = self.run_cli(
            "catalog", "update", "--item", "latte", "--price", "-2.5", "--json", expect_ok=False
        )
        self.assertEqual(bad_price["code"], "invalid_number")

    def test_italian_lookup_batch_inflection_typo_and_ambiguity(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "latte", "--json")

        _, res, _ = self.run_cli(
            "lookup",
            "--query", "latte",
            "--query", "sottiletta",
            "--query", "sotilette",
            "--query", "carta",
            "--query", "yogurt greco",
            "--json",
        )
        results = [as_dict(r) for r in as_list(res["results"])]
        by_q: dict[str, JsonObject] = {str(r["query"]): r for r in results}

        self.assertEqual(by_q["latte"]["status"], "exact")
        self.assertTrue(as_dict(by_q["latte"]["match"])["in_active_list"])

        self.assertEqual(by_q["sottiletta"]["status"], "exact")
        self.assertEqual(as_dict(by_q["sottiletta"]["match"])["id"], "sottilette")
        self.assertEqual(by_q["sottiletta"]["match_type"], "inflection")

        self.assertEqual(by_q["sotilette"]["status"], "exact")
        self.assertEqual(as_dict(by_q["sotilette"]["match"])["id"], "sottilette")
        self.assertEqual(by_q["sotilette"]["match_type"], "fuzzy")

        self.assertEqual(by_q["carta"]["status"], "ambiguous")
        self.assertEqual(as_dict(as_list(by_q["carta"]["candidates"])[0])["id"], "carta-igienica")

        self.assertEqual(by_q["yogurt greco"]["status"], "not_found")

    def test_italian_inflection_avoids_gender_false_positives_and_supports_ghi_io(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("catalog", "add", "--name", "Panno microfibra", "--id", "panno", "--alias", "panno", "--json")
        self.run_cli("catalog", "add", "--name", "Fungo porcino", "--id", "fungo", "--alias", "fungo", "--json")
        self.run_cli("catalog", "add", "--name", "Olio EVO", "--id", "olio", "--alias", "olio", "--json")

        _, res, _ = self.run_cli(
            "lookup",
            "--query", "panna",
            "--query", "funghi",
            "--query", "oli",
            "--json",
        )
        by_q: dict[str, JsonObject] = {str(as_dict(r)["query"]): as_dict(r) for r in as_list(res["results"])}
        self.assertNotEqual(by_q["panna"]["status"], "exact")
        self.assertEqual(by_q["funghi"]["status"], "exact")
        self.assertEqual(as_dict(by_q["funghi"]["match"])["id"], "fungo")
        self.assertEqual(by_q["oli"]["status"], "exact")
        self.assertEqual(as_dict(by_q["oli"]["match"])["id"], "olio")

    def test_duplicates_variants_overrides_and_one_off(self) -> None:
        self.seed_basic_catalog()

        _, r1, _ = self.run_cli("list", "add", "--item", "latte", "--json")
        self.assertEqual(r1["status"], "added")
        self.assertEqual(as_dict(r1["entry"])["qty"], 1)

        _, r2, _ = self.run_cli("list", "add", "--item", "latte", "--json")
        self.assertEqual(r2["status"], "already_in_list")
        self.assertEqual(as_dict(r2["entry"])["qty"], 1)

        _, r3, _ = self.run_cli("list", "add", "--item", "latte", "--qty", "2", "--increment", "--json")
        self.assertEqual(r3["status"], "incremented")
        self.assertEqual(as_dict(r3["entry"])["qty"], 3)

        _, r4, _ = self.run_cli("list", "add", "--item", "latte", "--brand", "Parmalat", "--json")
        self.assertEqual(r4["status"], "overridden")
        self.assertEqual(as_dict(r4["entry"])["brand"], "Parmalat")
        self.assertEqual(as_dict(r4["entry"])["qty"], 3)

        _, r5, _ = self.run_cli(
            "list", "add", "--item", "latte", "--brand", "Centrale", "--qty", "1", "--increment", "--override", "--json"
        )
        self.assertEqual(r5["status"], "overridden")
        self.assertEqual(as_dict(r5["entry"])["brand"], "Centrale")
        self.assertEqual(as_dict(r5["entry"])["qty"], 4)

        _, p1, _ = self.run_cli("list", "add", "--item", "pasta", "--variant", "Spaghetti n.12", "--qty", "1", "--json")
        _, p2, _ = self.run_cli("list", "add", "--item", "pasta", "--variant", "Rigatoni n.24", "--qty", "2", "--json")
        self.assertEqual(p1["status"], "added")
        self.assertEqual(p2["status"], "added")
        self.assertNotEqual(as_dict(p1["entry"])["entry_id"], as_dict(p2["entry"])["entry_id"])

        _, ov, _ = self.run_cli(
            "list", "add",
            "--item", "sottilette",
            "--name", "Sottilette Light",
            "--override",
            "--json",
        )
        self.assertTrue(as_dict(ov["entry"])["override"])
        _, cat_sott, _ = self.run_cli("catalog", "get", "--item", "sottilette", "--json")
        self.assertEqual(as_dict(cat_sott["item"])["name"], "Sottilette Classiche")

        _, oo, _ = self.run_cli(
            "list", "add",
            "--one-off",
            "--name", "Candele per torta",
            "--store", "Supermercato",
            "--aisle", "Altro",
            "--price", "3,50",
            "--url", "Amazon=https://www.amazon.it/dp/B00CANDELE",
            "--json",
        )
        self.assertTrue(as_dict(oo["entry"])["one_off"])
        self.assertIsNone(as_dict(oo["entry"])["catalog_id"])
        _, cat_lookup, _ = self.run_cli("lookup", "--query", "candele per torta", "--json")
        self.assertEqual(cat_lookup["status"], "not_found")

    def test_multistore_totals_and_close_keeping_sottilette(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "latte", "--qty", "2", "--json")
        self.run_cli("list", "add", "--item", "sottilette", "--json")
        self.run_cli("list", "add", "--item", "carta-igienica", "--json")
        self.run_cli(
            "list", "add",
            "--one-off",
            "--name", "Cerotti assortiti",
            "--store", "Farmacia",
            "--aisle", "Altro",
            "--price", "4,00",
            "--json",
        )

        _, show_all, _ = self.run_cli("list", "show", "--json")
        self.assertEqual(show_all["count"], 4)
        totals = as_dict(show_all["totals"])
        store_totals = as_dict(show_all["store_totals"])
        self.assertEqual(totals["estimated_total"], 10.21)
        self.assertEqual(totals["unpriced_count"], 1)
        self.assertEqual(as_dict(store_totals["Supermercato"])["estimated_total"], 6.21)
        self.assertEqual(as_dict(store_totals["Farmacia"])["estimated_total"], 4.00)

        _, close_farm, _ = self.run_cli("close", "--store", "Farmacia", "--date", "2026-12-18", "--json")
        self.assertEqual(close_farm["purchased_count"], 1)
        self.assertEqual(close_farm["remaining_total_count"], 3)

        _, close_sup, _ = self.run_cli(
            "close",
            "--store", "Supermercato",
            "--except", "sottilette",
            "--date", "2026-12-19",
            "--notes", "Sottilette finite allo scaffale",
            "--json",
        )
        self.assertEqual(close_sup["purchased_count"], 2)
        self.assertEqual(close_sup["kept_in_scope_count"], 1)
        kept0 = as_dict(as_list(close_sup["kept_in_scope"])[0])
        self.assertEqual(kept0["catalog_id"], "sottilette")
        self.assertFalse(kept0["checked"])

        _, after, _ = self.run_cli("list", "show", "--json")
        self.assertEqual(after["count"], 1)
        self.assertEqual(as_dict(as_list(after["items"])[0])["catalog_id"], "sottilette")

        _, latte_cat, _ = self.run_cli("catalog", "get", "--item", "latte", "--json")
        _, sott_cat, _ = self.run_cli("catalog", "get", "--item", "sottilette", "--json")
        self.assertEqual(as_dict(latte_cat["item"])["times_bought"], 1)
        self.assertEqual(as_dict(latte_cat["item"])["last_bought"], "2026-12-19")
        self.assertEqual(as_dict(sott_cat["item"])["times_bought"], 0)
        self.assertIsNone(as_dict(sott_cat["item"])["last_bought"])

        _, hist, _ = self.run_cli("history", "--json")
        self.assertEqual(hist["count"], 2)
        trips = [as_dict(t) for t in as_list(hist["trips"])]
        self.assertEqual(trips[0]["date"], "2026-12-19")
        self.assertEqual(trips[1]["stores"], ["Farmacia"])

        _, hist_latte, _ = self.run_cli("history", "--item", "latte", "--json")
        self.assertEqual(hist_latte["count"], 1)
        latte_trip = as_dict(as_list(hist_latte["trips"])[0])
        self.assertEqual(latte_trip["purchased_count"], 1)
        self.assertEqual(latte_trip["estimated_total"], 3.78)
        self.assertEqual(latte_trip["unpriced_count"], 0)

        storico_md = (self.data_dir / "storico.md").read_text(encoding="utf-8")
        self.assertIn("Sottilette finite allo scaffale", storico_md)
        self.assertIn("_Non trovati / lasciati in lista:_ Sottilette Classiche", storico_md)

    def test_backdated_close_does_not_regress_last_bought(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "latte", "--json")
        self.run_cli("close", "--date", "2026-12-19", "--json")

        self.run_cli("list", "add", "--item", "latte", "--json")
        self.run_cli("close", "--date", "2026-12-10", "--json")

        _, latte_cat, _ = self.run_cli("catalog", "get", "--item", "latte", "--json")
        self.assertEqual(as_dict(latte_cat["item"])["times_bought"], 2)
        self.assertEqual(as_dict(latte_cat["item"])["last_bought"], "2026-12-19")

    def test_catalog_update_sync_active_preserves_multistore_entries(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "latte", "--store", "Supermercato", "--json")
        self.run_cli("list", "add", "--item", "latte", "--store", "Online", "--json")

        _, upd_price, _ = self.run_cli(
            "catalog", "update", "--item", "latte", "--price", "2,15", "--sync-active", "--json"
        )
        self.assertEqual(sorted(str(x) for x in as_list(upd_price["synced_active_entries"])), [
            "latte__online",
            "latte__supermercato",
        ])

        _, show1, _ = self.run_cli("list", "show", "--json")
        items1 = {str(as_dict(i)["entry_id"]): as_dict(i) for i in as_list(show1["items"])}
        self.assertEqual(items1["latte__supermercato"]["store"], "Supermercato")
        self.assertEqual(items1["latte__supermercato"]["price"], 2.15)
        self.assertEqual(items1["latte__online"]["store"], "Online")
        self.assertEqual(items1["latte__online"]["price"], 2.15)

        self.run_cli("catalog", "update", "--item", "latte", "--store", "Esselunga", "--sync-active", "--json")
        _, show2, _ = self.run_cli("list", "show", "--json")
        items2 = {str(as_dict(i)["entry_id"]): as_dict(i) for i in as_list(show2["items"])}
        self.assertIn("latte__esselunga", items2)
        self.assertEqual(items2["latte__esselunga"]["store"], "Esselunga")
        self.assertIn("latte__online", items2)
        self.assertEqual(items2["latte__online"]["store"], "Online")

    def test_close_aborts_on_invalid_except_typo(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "latte", "--json")
        self.run_cli("list", "add", "--item", "sottilette", "--json")

        _, err, _ = self.run_cli("close", "--except", "prodotto-inesistente", "--json", expect_ok=False)
        self.assertEqual(err["code"], "except_not_found")

        _, show, _ = self.run_cli("list", "show", "--json")
        self.assertEqual(show["count"], 2)

    def test_manual_markdown_checkbox_sync_and_checked_only_close(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "latte", "--json")
        self.run_cli("list", "add", "--item", "sottilette", "--json")

        md_path = self.data_dir / "lista.md"
        md_text = md_path.read_text(encoding="utf-8")
        updated_md = md_text.replace("- [ ] **Latte intero UHT 1L**", "- [x] **Latte intero UHT 1L**")
        self.assertNotEqual(md_text, updated_md)
        md_path.write_text(updated_md, encoding="utf-8")

        _, res, _ = self.run_cli("close", "--checked-only", "--json")
        self.assertEqual(res["purchased_count"], 1)
        self.assertEqual(as_dict(as_list(res["purchased"])[0])["catalog_id"], "latte")
        self.assertEqual(res["kept_in_scope_count"], 1)
        self.assertEqual(as_dict(as_list(res["kept_in_scope"])[0])["catalog_id"], "sottilette")

    def test_manual_markdown_checkbox_sync_duplicate_titles_in_same_store(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "latte", "--json")
        self.run_cli(
            "list", "add",
            "--one-off",
            "--name", "Latte intero UHT 1L",
            "--store", "Supermercato",
            "--aisle", "Altro",
            "--json",
        )

        md_path = self.data_dir / "lista.md"
        md_text = md_path.read_text(encoding="utf-8")
        updated_md = md_text.replace("- [ ] **Latte intero UHT 1L** (Granarolo)", "- [x] **Latte intero UHT 1L** (Granarolo)", 1)
        self.assertNotEqual(md_text, updated_md)
        md_path.write_text(updated_md, encoding="utf-8")

        _, show, _ = self.run_cli("list", "show", "--json")
        by_id = {str(as_dict(i)["entry_id"]): as_dict(i) for i in as_list(show["items"])}
        self.assertTrue(by_id["latte__supermercato"]["checked"])
        self.assertFalse(by_id["oneoff-latte-intero-uht-1l__supermercato"]["checked"])

    def test_list_update_sync_catalog_for_price_urls_collisions_and_unit(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "sottilette", "--json")

        _, upd, _ = self.run_cli(
            "list", "update",
            "--item", "sottilette",
            "--price", "2,65",
            "--url", "Esselunga=https://www.esselungaacasa.it/sottilette-kraft",
            "--sync-catalog",
            "--json",
        )
        self.assertTrue(upd["synced_catalog"])
        entry = as_dict(upd["entry"])
        self.assertEqual(entry["price"], 2.65)
        self.assertEqual(len(as_list(entry["urls"])), 1)

        _, cat, _ = self.run_cli("catalog", "get", "--item", "sottilette", "--json")
        cat_item = as_dict(cat["item"])
        self.assertEqual(cat_item["price"], 2.65)
        self.assertEqual(as_dict(as_list(cat_item["urls"])[0])["label"], "Esselunga")

        _, col_err, _ = self.run_cli(
            "list", "update",
            "--item", "sottilette",
            "--name", "Latte intero UHT 1L",
            "--sync-catalog",
            "--json",
            expect_ok=False,
        )
        self.assertEqual(col_err["code"], "alias_collision")

        _, unit_upd, _ = self.run_cli(
            "list", "update", "--item", "sottilette", "--unit", "conf", "--sync-catalog", "--json"
        )
        self.assertEqual(as_dict(unit_upd["entry"])["price_unit"], "conf")
        _, cat_after_unit, _ = self.run_cli("catalog", "get", "--item", "sottilette", "--json")
        self.assertEqual(as_dict(cat_after_unit["item"])["price_unit"], "conf")

    def test_non_finite_numbers_invalid_date_empty_fields_and_corrupted_json(self) -> None:
        self.seed_basic_catalog()

        _, nan_err, _ = self.run_cli("catalog", "add", "--name", "Acqua", "--price", "nan", "--json", expect_ok=False)
        self.assertEqual(nan_err["code"], "invalid_number")

        _, inf_err, _ = self.run_cli(
            "list", "add", "--one-off", "--name", "Sale", "--qty", "inf", "--json", expect_ok=False
        )
        self.assertEqual(inf_err["code"], "invalid_number")

        code_cat_qty, _, cat_qty_stderr = self.run_cli(
            "catalog", "add", "--name", "Sale", "--qty", "2", "--json", expect_ok=False
        )
        self.assertEqual(code_cat_qty, 2)
        self.assertIn("unrecognized arguments: --qty", cat_qty_stderr)

        _, empty_store, _ = self.run_cli("catalog", "add", "--name", "Pepe", "--store", "   ", "--json", expect_ok=False)
        self.assertEqual(empty_store["code"], "invalid_argument")

        _, empty_name, _ = self.run_cli("catalog", "update", "--item", "latte", "--name", "   ", "--json", expect_ok=False)
        self.assertEqual(empty_name["code"], "invalid_argument")

        self.run_cli("list", "add", "--item", "latte", "--json")
        _, bad_date, _ = self.run_cli("close", "--date", "not-a-date", "--json", expect_ok=False)
        self.assertEqual(bad_date["code"], "invalid_date")

        (self.data_dir / "lista.json").write_text("{broken json", encoding="utf-8")
        _, corrupt_err, corrupt_stderr = self.run_cli("list", "show", "--json", expect_ok=False)
        self.assertEqual(corrupt_err["code"], "corrupted_data")
        self.assertNotIn("Traceback", corrupt_stderr)

    def test_alias_collision_prevention(self) -> None:
        self.seed_basic_catalog()
        _, err, _ = self.run_cli(
            "catalog", "add",
            "--name", "Latte di avena",
            "--alias", "latte",
            "--json",
            expect_ok=False,
        )
        self.assertEqual(err["code"], "alias_collision")

    def test_urls_with_query_params_and_indifferente_brand(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "carta-igienica", "--json")
        _, uadd, _ = self.run_cli(
            "catalog", "url-add",
            "--item", "carta-igienica",
            "--url", "https://www.esselungaacasa.it/product?id=99&cat=casa",
            "--url", "Coop Online=https://www.easycoop.com/item?sku=123&qty=1",
            "--sync-active",
            "--json",
        )
        urls = [as_dict(u) for u in as_list(as_dict(uadd["item"])["urls"])]
        self.assertEqual(urls[0]["label"], "Esselunga")
        self.assertEqual(urls[0]["url"], "https://www.esselungaacasa.it/product?id=99&cat=casa")
        self.assertEqual(urls[1]["label"], "Coop Online")
        self.assertEqual(urls[1]["url"], "https://www.easycoop.com/item?sku=123&qty=1")

        md = (self.data_dir / "lista.md").read_text(encoding="utf-8")
        self.assertNotIn("indifferente", md.lower())
        self.assertIn("(4 rotoli)", md)
        self.assertIn("[Esselunga](https://www.esselungaacasa.it/product?id=99&cat=casa)", md)
        self.assertIn("[Coop Online](https://www.easycoop.com/item?sku=123&qty=1)", md)

    def test_check_uncheck_remove_config_and_store_collision_guard(self) -> None:
        self.seed_basic_catalog()
        self.run_cli("list", "add", "--item", "latte", "--store", "Supermercato", "--json")
        self.run_cli("list", "add", "--item", "latte", "--store", "Online", "--json")
        self.run_cli("list", "add", "--item", "sottilette", "--json")

        _, dup_err, _ = self.run_cli(
            "list", "update",
            "--item", "latte",
            "--filter-store", "Online",
            "--store", "Supermercato",
            "--json",
            expect_ok=False,
        )
        self.assertEqual(dup_err["code"], "duplicate_entry")

        _, chk, _ = self.run_cli("list", "check", "--item", "sottiletta", "--item", "sottilette", "--json")
        self.assertEqual(chk["updated_count"], 1)
        self.assertTrue(as_dict(as_list(chk["updated"])[0])["checked"])
        _, uchk, _ = self.run_cli("list", "uncheck", "--item", "sottiletta", "--json")
        self.assertFalse(as_dict(as_list(uchk["updated"])[0])["checked"])

        _, rem, _ = self.run_cli("list", "remove", "--item", "latte", "--store", "Online", "--json")
        self.assertEqual(rem["removed_count"], 1)

        _, cfg, _ = self.run_cli(
            "config", "set-aisles",
            "--aisle", "Dispensa",
            "--aisle", "Latticini & Frigo",
            "--aisle", "Altro",
            "--json",
        )
        self.assertEqual(as_list(as_dict(cfg["config"])["aisles"])[0], "Dispensa")

    def test_catalog_only_registration_and_markdown_rendering(self) -> None:
        self.run_cli(
            "catalog", "add",
            "--name", "Caffè Qualità Oro 250g",
            "--id", "caffe",
            "--alias", "caffè",
            "--brand", "Lavazza",
            "--size", "250g",
            "--aisle", "Dispensa",
            "--store", "Supermercato",
            "--price", "3,90",
            "--url", "Esselunga=https://www.esselungaacasa.it/caffe-lavazza",
            "--json",
        )
        self.run_cli(
            "catalog", "add",
            "--name", "Carta igienica",
            "--id", "carta-igienica-4",
            "--alias", "carta igienica",
            "--brand", "indifferente",
            "--size", "4 rotoli",
            "--aisle", "Casa & Igiene",
            "--store", "Supermercato",
            "--price", "2,49",
            "--json",
        )
        self.run_cli(
            "catalog", "add",
            "--name", "Frutta di stagione",
            "--id", "frutta",
            "--alias", "frutta",
            "--ask-mode", "always-ask",
            "--unit", "kg",
            "--aisle", "Ortofrutta",
            "--store", "Mercato",
            "--json",
        )

        _, active, _ = self.run_cli("list", "show", "--json")
        self.assertEqual(active["count"], 0)
        self.assertEqual(as_list(active["items"]), [])
        self.assertIn("Lista vuota", (self.data_dir / "lista.md").read_text(encoding="utf-8"))

        _, lookup_res, _ = self.run_cli("lookup", "--query", "caffè", "--query", "frutta", "--json")
        by_q = {str(as_dict(r)["query"]): as_dict(r) for r in as_list(lookup_res["results"])}
        self.assertEqual(by_q["caffè"]["status"], "exact")
        self.assertFalse(as_dict(by_q["caffè"]["match"])["in_active_list"])
        self.assertNotIn("default_qty", as_dict(by_q["caffè"]["match"]))
        self.assertEqual(as_dict(by_q["frutta"]["match"])["ask_mode"], "always-ask")
        self.assertFalse(as_dict(by_q["frutta"]["match"])["in_active_list"])

        _, cat_list, _ = self.run_cli("catalog", "list", "--json")
        self.assertEqual(cat_list["count"], 3)
        md = str(cat_list["markdown"])
        self.assertIn("# Catalogo prodotti", md)
        self.assertIn("## Supermercato", md)
        self.assertIn("## Mercato", md)
        self.assertIn("**Caffè Qualità Oro 250g** (Lavazza) (`caffe`)", md)
        self.assertIn("**Carta igienica** (4 rotoli) (`carta-igienica-4`) — ~€2,49/pz", md)
        self.assertIn("~€3,90/pz", md)
        self.assertIn("[Esselunga](https://www.esselungaacasa.it/caffe-lavazza)", md)
        self.assertIn("unità: kg", md)
        self.assertIn("chiedi sempre", md)
        self.assertNotIn("qt. abituale", md)

        _, cat_chat, _ = self.run_cli("catalog", "list", "--chat", "--json")
        self.assertIn("[Esselunga](<https://www.esselungaacasa.it/caffe-lavazza>)", str(cat_chat["markdown"]))


if __name__ == "__main__":
    unittest.main()
