"""Occurrence-level regression tests for the regimen and history generators."""
from __future__ import annotations

import random
import re
import unittest
from collections import defaultdict
from unittest.mock import patch

import generate_dataset as gen
import regimen_events as events
from export_csv import _select_test_groups
from regimen_events import Event
from semantic_checks import semantic_errors


class RegimenEventTests(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(42)
        self.drugs = gen.DrugSampler(gen.load_drug_table(gen.DRUG_TABLE_PATH), self.rng)
        self.regimens = gen.RegimenSampler(
            gen.load_regimen_table(gen.REGIMEN_TABLE_PATH), self.rng,
            set(self.drugs.all_drugs), self.drugs.dose_profiles,
            gen.load_conditions_by_regimen(gen.CONDITIONS_PATH, gen.REGIMEN_TABLE_PATH),
        )

    def test_full_expansion_after_historical_list(self):
        # The parenthetical acronym repeats both named components of the current event.
        with patch.object(gen, "_note_type", return_value="medication_reconciliation"):
            sample = events._sample(
                events.HISTORY, events.TEMPLATES[events.HISTORY][0], self.rng, 1757,
                previous=Event("historical", ("Abiraterone", "Apalutamide")),
                current=Event("current", ("mitoxantrone", "Vinorelbine"), "MV"),
                cycles=6,
            )
        expected = [
            ("abiraterone", "Abiraterone", "historical", 24, 35),
            ("apalutamide", "Apalutamide", "historical", 40, 51),
            ("mitoxantrone", "mitoxantrone", "current", 77, 89),
            ("vinorelbine", "Vinorelbine", "current", 94, 105),
        ]
        self.assertEqual(gen._finalize_sample(sample).to_dict(), {
            "sample_id": "ONCORX-1757",
            "clinical_text": "Previously treated with abiraterone and apalutamide (6 cycles). "
                             "Now starting mitoxantrone and vinorelbine (mv).",
            "category": "C4_CONTEXT_SAFETY", "subcategory": "C4.4_med_history_conflict",
            "difficulty": "Hard", "note_type": "medication_reconciliation",
            "num_drugs": 4, "regimen_mentions": [],
            "drug_mentions": [
                dict(drug_surface=surface, drug_normalized=drug, status=status,
                     start_char=start, end_char=end, evidence_type="explicit_surface",
                     uncertain=False, negated=False, allergy=False)
                for surface, drug, status, start, end in expected
            ],
        })

    def test_lists_are_literal_even_when_the_table_has_a_joined_name(self):
        for separator in (" and ", " / ", " + "):
            with self.subTest(separator=separator):
                _, drugs, regimens = events._render(
                    "Now starting {current}.",
                    current=Event("current", ("Abiraterone", "Apalutamide"), separator=separator),
                )
                self.assertEqual(regimens, [])
                self.assertEqual([d["drug_surface"] for d in drugs], ["abiraterone", "apalutamide"])
                self.assertEqual({d["evidence_type"] for d in drugs}, {"explicit_surface"})

    def test_independent_alias_and_later_full_expansion(self):
        sample = events._sample(
            events.HISTORY, events.TEMPLATES[events.HISTORY][8], self.rng, 1,
            previous=Event("historical", alias="BR"),
            current=Event("current", ("Bendamustine", "Rituximab"), "BR"),
        )
        sample = gen._finalize_sample(sample)
        self.assertEqual(len(sample.regimen_mentions), 1)
        self.assertEqual(sample.regimen_mentions[0]["regimen_surface"], "BR")
        self.assertEqual(sample.num_drugs, 2)
        self.assertEqual([(d["drug_normalized"], d["drug_surface"], d["status"], d["evidence_type"])
                          for d in sample.drug_mentions], [
            ("Bendamustine", "BR", "historical", "regimen_inference"),
            ("Rituximab", "BR", "historical", "regimen_inference"),
            ("Bendamustine", "bendamustine", "current", "explicit_surface"),
            ("Rituximab", "rituximab", "current", "explicit_surface"),
        ])
        for d in sample.drug_mentions[:2]:
            self.assertEqual((d["start_char"], d["end_char"]), (10, 12))

    def test_reject_unverified_name_or_partial_component(self):
        for name in ("ABVD", "abiraterone and apalutamide", "BR"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                Event("current", ("Abiraterone",), name)

    def test_partial_expansion_limits_administration_to_visible_component(self):
        for i in range(10):
            row = events.generate_c3_3(self.drugs, self.regimens, self.rng, i + 1)
            course, = row.regimen_mentions
            by_type = {d["evidence_type"]: d for d in row.drug_mentions}
            visible = by_type["explicit_surface"]
            inferred = by_type["regimen_inference"]
            planned = "next week" in row.clinical_text.lower()
            self.assertEqual(visible["status"], "planned" if planned else "current")
            self.assertEqual(inferred["status"], "planned" if planned else "unknown")
            self.assertEqual(inferred["drug_surface"], course["regimen_surface"])
            self.assertEqual(len(row.drug_mentions), 2)
            self.assertCountEqual([visible["drug_normalized"], inferred["drug_normalized"]],
                                  self.regimens.clean_table[course["regimen_surface"]])

    def test_repeated_surface_preserves_distinct_doses_and_offsets(self):
        row = events._sample(
            events.HISTORY, "Previously took {first}. Now restarting {second}.", self.rng, 1,
            first=Event("historical", ("Prednisone",), doses=({"dose": "10 mg", "route": "PO"},)),
            second=Event("current", ("Prednisone",), doses=({"dose": "20 mg", "route": "PO"},)),
        )
        row = gen._finalize_sample(row)
        self.assertEqual(row.num_drugs, 1)
        self.assertEqual([(d["status"], d["sig"]["dose_value"], d["start_char"])
                          for d in row.drug_mentions], [
            ("historical", "10", row.clinical_text.index("prednisone")),
            ("current", "20", row.clinical_text.rindex("prednisone")),
        ])

    def test_consolidation_owns_its_count_even_when_counts_match(self):
        for n, m in ((4, 2), (6, 4), (7, 2), (4, 4)):
            for idx in (1, 7):
                with self.subTest(n=n, m=m, idx=idx), patch.object(
                    self.rng, "randint", side_effect=[n, m]
                ):
                    row = events.generate_c3_4(self.regimens, [], self.rng, idx)
                    self.assertEqual(re.findall(r"(\d+) cycles", row.clinical_text), [str(n), str(m)])
                    self.assertEqual([(r["intent"], r.get("cycle_info")) for r in row.regimen_mentions],
                                     [("induction", f"{n} cycles"), ("consolidation", f"{m} cycles")])
                    next_status = "planned" if "next week" in row.clinical_text else "current"
                    self.assertEqual([d["status"] for d in row.drug_mentions],
                                     ["historical"] * 2 + [next_status] * 2)

    def test_no_maintenance_count_or_generic_stage(self):
        for idx in range(1, 11):
            row = events.generate_c3_4(self.regimens, ["acute myeloid leukemia",
                                                      "graft versus host disease"], self.rng, idx)
            self.assertNotRegex(row.clinical_text.lower(), r"\bstage\b")
            if "maintenance" in row.clinical_text.lower():
                induction, maintenance = row.regimen_mentions
                self.assertEqual(induction["intent"], "induction")
                self.assertIn(induction["cycle_info"], row.clinical_text)
                self.assertEqual(maintenance["intent"], "maintenance")
                self.assertNotIn("cycle_info", maintenance)

    def test_reject_cycle_or_status_copied_between_events(self):
        with patch.object(self.rng, "randint", side_effect=[6, 4]):
            row = events.generate_c3_4(self.regimens, [], self.rng, 1).to_dict()
        self.assertEqual(semantic_errors(row), [])
        row["regimen_mentions"][1]["cycle_info"] = "6 cycles"
        self.assertTrue(any("cycle_info" in e for e in semantic_errors(row)))
        row["regimen_mentions"][1]["cycle_info"] = "4 cycles"
        for d in row["drug_mentions"][:2]:
            d["status"] = "current"
        self.assertTrue(any("historical" in e for e in semantic_errors(row)))

    def test_condition_links_do_not_cross_projected_components(self):
        # CF links to several other drugs in the upstream source. The named
        # combination is recoverable, but its indication cannot be assumed.
        self.assertIn("CF", events._aliases())
        self.assertNotIn("CF", events._condition_aliases())
        self.assertIn("BR", events._condition_aliases())
        for idx in (1, 2, 3, 7, 8):
            row = events.generate_c3_4(self.regimens, [], self.rng, idx)
            a, b = [self.regimens.conditions_by_regimen[m["regimen_surface"]]
                    for m in row.regimen_mentions]
            self.assertTrue(set(a).intersection(b))

    def test_cumulative_exposure_and_current_drug_are_separate(self):
        with patch.object(self.rng, "sample", return_value=["Vincristine", "Doxorubicin"]):
            row = events.generate_c4_4(self.drugs, self.regimens, [], self.rng, 8)
        earlier, current = row.drug_mentions
        self.assertIn(earlier["drug_normalized"], events.CUMULATIVE_DOSE_LIMITS)
        self.assertNotEqual(earlier["drug_normalized"], current["drug_normalized"])
        self.assertEqual([earlier["status"], current["status"]], ["historical", "current"])
        self.assertNotIn("sig", earlier)
        self.assertNotIn("sig", current)

    def test_history_uncertainty_scope_and_split(self):
        groups = defaultdict(list)
        positives = set()
        for idx in range(1751, 1801):
            row = events.generate_c4_4(self.drugs, self.regimens, [], self.rng, idx)
            template_id = events.TEMPLATES[events.HISTORY].index(gen._LAST_TEMPLATE_TEXT)
            key = f"{events.HISTORY}:{template_id:03d}"
            groups[key].append(row.sample_id)
            text = row.clinical_text
            tentative = "May start" in text or "Considering" in text
            unconfirmed = "unsure" in text or "unconfirmed" in text
            flagged = [d for d in row.drug_mentions if d["uncertain"]]
            self.assertEqual(len(flagged), int(tentative or unconfirmed))
            if flagged:
                positives.add(row.sample_id)
                self.assertEqual(flagged[0]["status"], "planned" if tentative else "historical")
                self.assertEqual([d["status"] for d in row.drug_mentions if not d["uncertain"]], ["current"])
            if "Will start" in text:
                self.assertEqual([d["status"] for d in row.drug_mentions], ["historical", "planned"])
        held_out = _select_test_groups(events.HISTORY, groups, 10)
        test_ids = {sid for key in held_out for sid in groups[key]}
        self.assertEqual(len(positives & test_ids), 5)
        self.assertEqual(len(positives - test_ids), 15)


if __name__ == "__main__":
    unittest.main()
