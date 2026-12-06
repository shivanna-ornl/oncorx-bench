"""Manually labeled examples and counterexamples, independent of the renderer."""
from __future__ import annotations

import unittest
from copy import deepcopy

from semantic_checks import semantic_errors


def note(text, subcategory):
    return {"clinical_text": text, "subcategory": subcategory,
            "drug_mentions": [], "regimen_mentions": []}


def add_drug(row, surface, name, status, *, occurrence=1, inferred=False, **kwargs):
    text = row["clinical_text"]
    start = -1
    for _ in range(occurrence):
        start = text.index(surface, start + 1)
    obj = dict(drug_surface=surface, drug_normalized=name, status=status, start_char=start,
               end_char=start + len(surface), negated=False, allergy=False, uncertain=False,
               evidence_type="regimen_inference" if inferred else "explicit_surface")
    obj.update(kwargs)
    row["drug_mentions"].append(obj)
    return obj


def add_course(row, name, status, *, expanded=(), occurrence=1, **kwargs):
    drugs = {"CE": ["Carboplatin", "Etoposide"], "BR": ["Bendamustine", "Rituximab"]}[name]
    for drug in drugs:
        if drug not in expanded:
            add_drug(row, name, drug, status, inferred=True, occurrence=occurrence)
    start = -1
    for _ in range(occurrence):
        start = row["clinical_text"].index(name, start + 1)
    course = dict(regimen_surface=name, regimen_normalized=name, components_normalized=drugs,
                  start_char=start, end_char=start + len(name), **kwargs)
    row["regimen_mentions"].append(course)
    return course


class SemanticChecks(unittest.TestCase):
    def valid(self, row):
        self.assertEqual(semantic_errors(row), [])

    def rejects(self, row, message):
        errors = semantic_errors(row)
        self.assertTrue(any(message in error for error in errors), errors)

    def test_same_drug_two_events(self):
        row = note("Previously received Cisplatin. Now starting Cisplatin.", "C4.4")
        prior = add_drug(row, "Cisplatin", "Cisplatin", "historical")
        add_drug(row, "Cisplatin", "Cisplatin", "current", occurrence=2)
        self.valid(row)
        prior["status"] = "current"
        self.rejects(row, "historical")
        row["drug_mentions"].pop(0)
        self.rejects(row, "missing literal")

    def test_full_list_and_separate_acronym(self):
        row = note("Completed CE last year. Now starting Carboplatin and Etoposide (CE).", "C4.4")
        add_course(row, "CE", "historical")
        add_drug(row, "Carboplatin", "Carboplatin", "current")
        add_drug(row, "Etoposide", "Etoposide", "current")
        self.valid(row)
        add_course(row, "CE", "current", occurrence=2)
        self.rejects(row, "redundant regimen")

    def test_plain_list_is_not_an_identifier(self):
        row = note("Now starting Carboplatin and Etoposide.", "C3.1")
        add_drug(row, "Carboplatin", "Carboplatin", "current")
        add_drug(row, "Etoposide", "Etoposide", "current")
        self.valid(row)
        add_drug(row, "Carboplatin and Etoposide", "Carboplatin", "current", inferred=True)
        self.rejects(row, "not a supported regimen identifier")

    def test_partial_expansion_does_not_establish_administration(self):
        row = note("CE protocol: Carboplatin given today.", "C3.3")
        add_course(row, "CE", "unknown", expanded=["Carboplatin"])
        add_drug(row, "Carboplatin", "Carboplatin", "current")
        self.valid(row)
        wrong = deepcopy(row)
        wrong["drug_mentions"][0]["status"] = "current"
        self.rejects(wrong, "expected 'unknown'")
        row["drug_mentions"][0]["drug_normalized"] = "Carboplatin"
        self.rejects(row, "expected inference")

    def test_alias_is_not_a_substring(self):
        row = note("Now starting CE.", "C3.2")
        course = add_course(row, "CE", "current")
        self.valid(row)
        course["components_normalized"].reverse()
        self.rejects(row, "incorrect CE regimen mapping")
        row["clinical_text"] = "Now starting CEF."
        self.rejects(row, "not a supported regimen identifier")

    def test_cycle_and_intent_scope(self):
        for phase, count in [("consolidation", 2), ("consolidation", 4), ("maintenance", None)]:
            with self.subTest(phase=phase, count=count):
                tail = f" x {count} cycles" if count else ""
                row = note("Completed induction with CE x 4 cycles. "
                           f"Now starting {phase} with BR{tail}.", "C3.4")
                prior = add_course(row, "CE", "historical", intent="induction", cycle_info="4 cycles")
                current = add_course(row, "BR", "current", intent=phase)
                if count:
                    current["cycle_info"] = f"{count} cycles"
                self.valid(row)
                prior["intent"] = phase
                self.rejects(row, "expected local intent")
                prior["intent"] = "induction"
                current["cycle_info"] = "4 cycles" if count != 4 else "3 cycles"
                self.rejects(row, "local cycles")

    def test_same_alias_different_cycle_and_interval(self):
        row = note("Completed induction with CE x 4 cycles. "
                   "Now starting consolidation with CE x 2 cycles, q3w.", "C3.4")
        prior = add_course(row, "CE", "historical", intent="induction", cycle_info="4 cycles")
        add_course(row, "CE", "current", occurrence=2, intent="consolidation", cycle_info="2 cycles, q3w")
        self.valid(row)
        prior["cycle_info"] = "4 cycles, q3w"
        self.rejects(row, "local cycles")

    def test_taper_owner(self):
        for first in ("Prednisone", "Dexamethasone"):
            with self.subTest(first=first):
                row = note(f"Previously received {first}. Now starting Dexamethasone taper: "
                           "40 mg PO day 1, 20 mg day 2-3, 10 mg day 4, then stop.", "C2.2")
                prior = add_drug(row, first, first, "historical")
                taper = add_drug(row, "Dexamethasone", "Dexamethasone", "current",
                                 occurrence=2 if first == "Dexamethasone" else 1,
                                 sig={"dose_value": "40", "dose_unit": "mg", "route": "PO",
                                      "taper": "40 mg → 20 mg → 10 mg"})
                self.valid(row)
                prior["sig"] = taper.pop("sig")
                self.rejects(row, "missing taper")
                self.rejects(row, "dose belongs to another occurrence")

    def test_dose_and_route_cannot_move_between_occurrences(self):
        row = note("Dexamethasone 4 mg IV. Dexamethasone 8 mg PO.", "C2.1")
        one = add_drug(row, "Dexamethasone", "Dexamethasone", "current",
                       sig={"dose_value": "4", "dose_unit": "mg", "route": "IV"})
        two = add_drug(row, "Dexamethasone", "Dexamethasone", "current", occurrence=2,
                       sig={"dose_value": "8", "dose_unit": "mg", "route": "PO"})
        self.valid(row)
        one["sig"], two["sig"] = two["sig"], one["sig"]
        self.rejects(row, "dose belongs to another occurrence")
        self.rejects(row, "route lacks local evidence")

    def test_definite_and_uncertain_treatments(self):
        for text, status, uncertain in [
            ("Scheduled to receive Cisplatin.", "planned", False),
            ("Begin Cisplatin the following week.", "planned", False),
            ("Rec: Cisplatin. Start date pending.", "planned", False),
            ("Now starting Cisplatin.", "current", False),
            ("May start Cisplatin next week.", "planned", True),
            ("Prior exposure to Cisplatin is unconfirmed.", "historical", True),
        ]:
            with self.subTest(text=text):
                row = note(text + " Currently taking Prednisone.", "C4.4")
                one = add_drug(row, "Cisplatin", "Cisplatin", status, uncertain=uncertain)
                two = add_drug(row, "Prednisone", "Prednisone", "current")
                self.valid(row)
                one["status"] = "current" if status != "current" else "planned"
                self.rejects(row, "status=")
                one["status"] = status
                (one if uncertain else two)["uncertain"] = not uncertain
                self.rejects(row, "uncertain=")

    def test_safety_flags_are_local(self):
        for text, status, field in [
            ("Allergy: Cisplatin. Continue Prednisone.", "unknown", "allergy"),
            ("Did not administer Cisplatin. Continue Prednisone.", "unknown", "negated"),
            ("Hold Cisplatin. Continue Prednisone.", "hold", None),
            ("D/C Cisplatin. Continue Prednisone.", "discontinued", None),
        ]:
            with self.subTest(text=text):
                row = note(text, "C5.4")
                first = add_drug(row, "Cisplatin", "Cisplatin", status)
                second = add_drug(row, "Prednisone", "Prednisone", "current")
                if field:
                    first[field] = True
                self.valid(row)
                key = field or "status"
                second[key] = first[key]
                self.rejects(row, key + "=")

    def test_no_generic_stage(self):
        for condition in ("acute myeloid leukemia", "graft versus host disease"):
            row = note(f"Now starting Cisplatin for {condition}.", "C3.1")
            add_drug(row, "Cisplatin", "Cisplatin", "current")
            self.valid(row)
            row["clinical_text"] = row["clinical_text"].replace("for ", "for stage IIA ")
            self.rejects(row, "stage without")

    def test_treatment_inside_taper_heading(self):
        for previous in ("Prednisone", "Dexamethasone"):
            with self.subTest(previous=previous):
                row = note(f"Dexamethasone taper following {previous} treatment: "
                           "40 mg PO day 1, 20 mg day 2-3, 10 mg day 4, then stop.", "C2.2")
                owner = add_drug(row, "Dexamethasone", "Dexamethasone", "current",
                                 sig={"dose_value": "40", "dose_unit": "mg", "route": "PO",
                                      "taper": "40 mg → 20 mg → 10 mg"})
                other = add_drug(row, previous, previous, "historical",
                                 occurrence=2 if previous == "Dexamethasone" else 1)
                self.valid(row)
                other["sig"] = owner.pop("sig")
                self.rejects(row, "preceding treatment cannot own")
                self.rejects(row, "dexamethasone taper is missing")

    def test_allergy_list_and_adverse_reaction(self):
        row = note("Allergies: Bevacizumab (hemorrhage), Sorafenib (nausea).", "C4.2")
        first = add_drug(row, "Bevacizumab", "Bevacizumab", "unknown", allergy=True)
        add_drug(row, "Sorafenib", "Sorafenib", "unknown", allergy=True)
        self.valid(row)
        first["allergy"] = False
        self.rejects(row, "allergy=")
        for reaction, allergy in [("anaphylaxis", True), ("hypersensitivity", True),
                                  ("peripheral neuropathy", False)]:
            with self.subTest(reaction=reaction):
                row = note(f"ADR: Oxaliplatin caused {reaction}.", "C4.2")
                drug = add_drug(row, "Oxaliplatin", "Oxaliplatin", "unknown", allergy=allergy)
                self.valid(row)
                drug["allergy"] = not allergy
                self.rejects(row, "allergy=")
