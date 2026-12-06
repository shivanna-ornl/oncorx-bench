"""Regression checks for templates that mix active, previous and future orders."""
import json
import random
import unittest
from pathlib import Path
from unittest.mock import patch

import generate_dataset as gen
from semantic_checks import semantic_errors


class MedicationOrderTests(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(42)
        self.sampler = gen.DrugSampler(gen.load_drug_table(gen.DRUG_TABLE_PATH), self.rng)

    def render(self, generator, subcategory, fragment):
        template, = [t for t in gen.TEMPLATES_BY_SUBCATEGORY[subcategory] if fragment in t]
        with patch.object(gen, "_pick_template", return_value=template):
            sample = generator(self.sampler, self.rng, 1)
        row = gen._finalize_sample(sample).to_dict()
        self.assertEqual(semantic_errors(row), [])
        return row

    def test_taper_after_previous_treatment(self):
        for previous in ("Prednisone", "Methylprednisolone", "Dexamethasone"):
            with self.subTest(previous=previous):
                choose = self.rng.choice
                def select(values):
                    if "Dexamethasone" in values and "Prednisone" in values and len(values) <= 4:
                        return previous
                    return choose(values)
                with patch.object(self.rng, "choice", side_effect=select):
                    row = self.render(gen.generate_c2_2, "C2.2_titration_taper", "taper following")
                first, second = row["drug_mentions"]
                self.assertEqual((first["drug_normalized"], first["start_char"]), ("Dexamethasone", 0))
                self.assertEqual(first["sig"], {"dose_value": "40", "dose_unit": "mg",
                                                "route": "PO", "taper": "40 mg → 20 mg → 10 mg"})
                self.assertEqual(second["drug_surface"], previous)
                self.assertEqual(second["status"], "historical")
                self.assertGreater(second["start_char"], first["end_char"])
                self.assertNotIn("sig", second)
                self.assertEqual(row["num_drugs"], 1 if previous == "Dexamethasone" else 2)

    def test_future_replacement_and_conditional_hold(self):
        for fn, key, text, expected in [
            (gen.generate_c1_1, "C1.1_single_drug_simple", "scheduled to receive", ["planned"]),
            (gen.generate_c1_1, "C1.1_single_drug_simple", "Start {drug1} today", ["current"]),
            (gen.generate_c1_3, "C1.3_two_drugs", "Will add", ["planned", "current"]),
            (gen.generate_c2_1, "C2.1_dose_route_freq", "Hold if", ["current"]),
            (gen.generate_c2_4, "C2.4_duration_stop", "the following week", ["current", "planned"]),
            (gen.generate_c4_1, "C4.1_discontinued_hold", "Temporarily holding", ["hold", "current"]),
            (gen.generate_c5_4, "C5.4_high_noise", "Start date pending", ["planned", "planned", "current"]),
        ]:
            with self.subTest(text=text):
                row = self.render(fn, key, text)
                mentions = row["drug_mentions"]
                self.assertEqual([m["status"] for m in mentions], expected)
                self.assertFalse(any(m["uncertain"] for m in mentions))
                mentions[0]["status"] = "unknown"
                self.assertTrue(semantic_errors(row))

    def test_cycle_heading_controls_day(self):
        row = self.render(gen.generate_c2_1, "C2.1_dose_route_freq", "Day {cycle_day}")
        row["drug_mentions"][0]["sig"]["cycle_day"] = "Day 9"
        self.assertTrue(semantic_errors(row))

    def test_release_contains_all_required_controls(self):
        folder = Path(__file__).resolve().parents[1] / "output"
        for split, expected in (("train", 15), ("test", 5)):
            path = folder / f"oncorx_bench_{split}.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            history = [r for r in rows if r["subcategory"].startswith("C4.4")]
            positives = [r for r in history if any(d["uncertain"] for d in r["drug_mentions"])]
            self.assertEqual(len(positives), expected)
            self.assertLess(len(positives), len(history))
            self.assertTrue(all(any(not d["uncertain"] for d in r["drug_mentions"]) for r in positives))
            self.assertTrue(any(d["status"] == "planned" and not d["uncertain"]
                                for r in rows for d in r["drug_mentions"]))
