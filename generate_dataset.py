#!/usr/bin/env python3
"""
OncoRx-Bench: Dataset generation pipeline.

Reads drug_table.csv and regimen_table.csv, fills clinical text templates
with grounded drug/regimen data, and produces annotated benchmark samples.

Usage:
    python generate_dataset.py              # generates to output/oncorx_bench.jsonl
    python generate_dataset.py --dry-run    # prints stats, writes nothing
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import sys
from pathlib import Path
from typing import Optional

from schema import (
    BenchmarkSample,
    DrugMention,
    DrugStatus,
    SigFields,
)
from dataset_config import (
    CATEGORY_DISTRIBUTION,
    DRUG_TABLE_PATH,
    REGIMEN_TABLE_PATH,
    CONDITIONS_PATH,
    OUTPUT_DIR,
    RANDOM_SEED,
    NOTE_TYPES,
    NOTE_TYPES_BY_SUBCATEGORY,
    SUPPORTIVE_CARE_DRUGS,
    DRUG_ABBREVIATIONS,
    MISSPELLING_PATTERNS,
    COMMON_DRUG_DOSES,
    ADVERSE_REACTIONS,
    ONCOLOGY_DRUGS,
    BRAND_NAME_MAP,
    PRN_DRUG_CONDITIONS,
    SUSPICIOUS_DRUG_BLOCKLIST,
    PREMEDICATION_APPROPRIATE,
    HIGH_NOISE_DRUGS,
)
# CLI runs and module imports must share the template recorder.
if __name__ == "__main__":
    sys.modules.setdefault("generate_dataset", sys.modules[__name__])

from regimen_events import generate_c3_1, generate_c3_2, generate_c3_3, generate_c3_4, generate_c4_4
from templates import TEMPLATES_BY_SUBCATEGORY


# ══════════════════════════════════════════════════════════════════════
# Knowledge-base loaders
# ══════════════════════════════════════════════════════════════════════

def _parse_list_cell(value: str) -> list[str]:
    """Parse JSON-array cells and comma-separated lists."""
    value = value.strip()
    if not value:
        return []
    if value.startswith("["):
        parsed = json.loads(value)
        if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
            raise ValueError("Expected a JSON array of strings")
        return [item.strip() for item in parsed if item.strip()]
    return [item.strip() for item in value.split(",") if item.strip()]


def load_drug_table(path: Path) -> dict[str, list[str]]:
    """Load drug_table.csv → {generic_name: [synonym1, synonym2, ...]}"""
    drugs: dict[str, list[str]] = {}
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        for row in reader:
            if len(row) < 2:
                continue
            name = row[0].strip()
            synonyms = _parse_list_cell(row[1])
            if name:
                drugs[name] = synonyms
    return drugs


def load_regimen_table(path: Path) -> dict[str, list[str]]:
    """Load regimen_table.csv → {regimen_name: [drug1, drug2, ...]}"""
    regimens: dict[str, list[str]] = {}
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        for row in reader:
            if len(row) < 2:
                continue
            name = row[0].strip()
            components = _parse_list_cell(row[1])
            if name and components:
                regimens[name] = components
    return regimens


def load_regimen_ids(path: Path) -> dict[str, str]:
    """Load the optional UOTD regimen identifier for each published name."""
    result: dict[str, str] = {}
    with open(path, "r", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        if "regimen_name" not in (reader.fieldnames or []):
            return result
        for row in reader:
            name = (row.get("regimen_name") or "").strip()
            regimen_id = (row.get("regimen_id") or "").strip()
            if name and regimen_id:
                result[name] = regimen_id
    return result


def load_conditions_by_regimen(
    condition_path: Path, regimen_path: Path
) -> dict[str, list[str]]:
    """Load UOTD-supported condition names for canonical names and aliases."""
    names_by_id: dict[str, list[str]] = {}
    for name, regimen_id in load_regimen_ids(regimen_path).items():
        names_by_id.setdefault(regimen_id, []).append(name)
    result: dict[str, set[str]] = {}
    with open(condition_path, "r", encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        for row in reader:
            condition = (row.get("condition_name") or "").strip()
            regimen_id = (row.get("regimen_id") or "").strip()
            for name in names_by_id.get(regimen_id, []):
                if condition:
                    result.setdefault(name, set()).add(condition)
    return {
        name: sorted(values, key=str.casefold)
        for name, values in result.items()
    }


def load_conditions(path: Path) -> list[str]:
    """Load unique condition names from Conditions_And_Regimens.csv."""
    conditions = set()
    if not path.exists():
        raise FileNotFoundError(f"Required condition table is missing: {path}")
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)
        name_idx = 1  # condition_name
        for row in reader:
            if len(row) > name_idx and row[name_idx].strip():
                conditions.add(row[name_idx].strip())
    if not conditions:
        raise ValueError(f"No condition names found in {path}")
    return sorted(conditions, key=str.casefold)


# ══════════════════════════════════════════════════════════════════════
# Random sampling helpers
# ══════════════════════════════════════════════════════════════════════

# Restrict independently sampled lists to specific dose/frequency pairs.
# These are generation constraints, not a clinical regimen formulary.
PAIRED_SCHEDULES = {
    "Pembrolizumab": {"200 mg": "q3w"},
    "Nivolumab": {"240 mg": "q2w", "480 mg": "q4w"},
    "Atezolizumab": {"840 mg": "q2w", "1200 mg": "q3w", "1680 mg": "q4w"},
    "Bevacizumab": {"5 mg/kg": "q2w", "10 mg/kg": "q2w", "15 mg/kg": "q3w"},
    "Trastuzumab": {"6 mg/kg": "q3w"},
    "Paclitaxel": {"175 mg/m2": "q3w", "80 mg/m2": "weekly"},
    "Oxaliplatin": {"85 mg/m2": "q2w", "130 mg/m2": "q3w"},
    "Irinotecan": {"180 mg/m2": "q2w"},
    "Fluorouracil": {"400 mg/m2": "q2w"},
    "Carboplatin": {"AUC 5": "day 1 q3w", "AUC 6": "day 1 q3w"},
    "Temozolomide": {"75 mg/m2": "daily x 42 days", "150 mg/m2": "days 1-5 q4w", "200 mg/m2": "days 1-5 q4w"},
    "Sunitinib": {"50 mg": "daily x 28 days q6w", "37.5 mg": "daily"},
    "Ondansetron": {"4 mg": "q8h PRN", "8 mg": "prior to chemo"},
    "Bleomycin": {"30 units": "days 1,8,15"},
}
INFUSION_TIMES = {"Nivolumab": "30 minutes", "Pembrolizumab": "30 minutes", "Docetaxel": "60 minutes"}


class DrugSampler:
    """Pulls diverse drugs from the knowledge base with dose information."""

    def __init__(self, drug_table: dict[str, list[str]], rng: random.Random):
        self.drug_table = drug_table
        self.all_drugs = list(drug_table.keys())
        self.by_casefold = {name.casefold(): name for name in self.all_drugs}
        self.rng = rng

        def resolve(values):
            return [self.by_casefold[value.casefold()] for value in values
                    if value.casefold() in self.by_casefold]

        # Curated oncology drugs that exist in the knowledge base
        self.oncology_drugs = resolve(ONCOLOGY_DRUGS)
        if not self.oncology_drugs:
            # Fallback to dosed drugs
            self.oncology_drugs = resolve(COMMON_DRUG_DOSES)

        self.dose_profiles: dict[str, dict[str, list[str]]] = {}
        for configured_name, profile in COMMON_DRUG_DOSES.items():
            canonical = self.by_casefold.get(configured_name.casefold())
            if canonical:
                self.dose_profiles[canonical] = {
                    "doses": list(profile["doses"]),
                    "routes": list(profile["routes"]),
                    "freq": list(profile["freq"]),
                }
        for configured_name, profile in PRN_DRUG_CONDITIONS.items():
            canonical = self.by_casefold.get(configured_name.casefold())
            if canonical and canonical not in self.dose_profiles:
                self.dose_profiles[canonical] = {
                    "doses": list(profile["doses"]),
                    "routes": list(profile["routes"]),
                    "freq": [profile["freq"]],
                }

        # Do not cross-product different formulations or independent dose/route schedules.
        self.dose_profiles["Methotrexate"] = {"doses": ["15 mg"], "routes": ["PO"], "freq": ["weekly"]}
        self.dose_profiles["Cyclophosphamide"] = {"doses": ["600 mg/m2"], "routes": ["IV"], "freq": ["day 1 q3w"]}
        self.dose_profiles["Etoposide"] = {"doses": ["100 mg/m2"], "routes": ["IV"], "freq": ["days 1-3 q3w"]}
        for name in ("Fentanyl", "Morphine", "Hydromorphone", "Prochlorperazine"):
            if name not in COMMON_DRUG_DOSES:
                self.dose_profiles.pop(name, None)

        for name, choices in PAIRED_SCHEDULES.items():
            if name in self.dose_profiles:
                self.dose_profiles[name]["doses"] = list(choices)
                self.dose_profiles[name]["freq"] = list(dict.fromkeys(choices.values()))

        # Build reverse map: synonym → generic
        self.synonym_to_generic: dict[str, str] = {}
        self.generic_to_brands: dict[str, list[str]] = {}
        for generic, syns in drug_table.items():
            for syn in syns:
                self.synonym_to_generic[syn.lower()] = generic

        # Use explicit brand name map for reliable brand lookups
        # Build reverse: generic → [brand1, brand2, ...]
        _brand_reverse: dict[str, list[str]] = {}
        for brand, generic in BRAND_NAME_MAP.items():
            _brand_reverse.setdefault(generic, []).append(brand)
        self.generic_to_brands = _brand_reverse

        # Drugs that have dose info
        self.dosed_drugs = sorted(self.dose_profiles, key=str.casefold)
        # Drugs that have adverse reaction info
        self.adr_drugs = resolve(ADVERSE_REACTIONS)

    def random_drug(self) -> str:
        return self.rng.choice(self.all_drugs)

    def random_oncology_drug(self) -> str:
        """Return a curated oncology-relevant drug."""
        return self.rng.choice(self.oncology_drugs)

    def random_dosed_drug(self) -> str:
        return self.rng.choice(self.dosed_drugs) if self.dosed_drugs else self.random_oncology_drug()

    def random_dose(self, drug: str, required_route: str | None = None) -> dict:
        """Return {dose, route, freq} for a drug."""
        if drug not in self.dose_profiles:
            raise ValueError(f"No curated dose profile for {drug!r}")
        info = self.dose_profiles[drug]
        if required_route and required_route not in info["routes"]:
            raise ValueError(
                f"Dose profile for {drug!r} does not support {required_route}"
            )
        dose = self.rng.choice(info["doses"])
        return {
            "dose": dose,
            "route": required_route or self.rng.choice(info["routes"]),
            "freq": PAIRED_SCHEDULES[drug][dose] if drug in PAIRED_SCHEDULES else self.rng.choice(info["freq"]),
        }

    def random_brand(self, drug: str) -> Optional[str]:
        brands = self.generic_to_brands.get(drug, [])
        return self.rng.choice(brands) if brands else None

    def random_supportive(self) -> str:
        candidates = [
            self.by_casefold[d.casefold()]
            for d in SUPPORTIVE_CARE_DRUGS
            if d.casefold() in self.by_casefold
            and self.by_casefold[d.casefold()] in self.dose_profiles
        ]
        if not candidates:
            candidates = SUPPORTIVE_CARE_DRUGS
        return self.rng.choice(candidates)

    def random_adr_drug(self) -> str:
        return self.rng.choice(self.adr_drugs) if self.adr_drugs else self.random_drug()


class RegimenSampler:
    """Pulls diverse regimens from the knowledge base."""

    def __init__(self, regimen_table: dict[str, list[str]], rng: random.Random,
                 drug_names_set: set[str] | None = None,
                 dose_profiles: dict[str, dict] | None = None,
                 conditions_by_regimen: dict[str, list[str]] | None = None):
        self.regimen_table = regimen_table
        self.rng = rng

        # Filter out regimens with suspicious/non-drug components
        blocked = {value.casefold() for value in SUSPICIOUS_DRUG_BLOCKLIST}
        known = {value.casefold() for value in (drug_names_set or set())}
        self.clean_table = {
            name: drugs for name, drugs in regimen_table.items()
            if drugs
            and not any(d.casefold() in blocked for d in drugs)
            and (not known or all(d.casefold() in known for d in drugs))
        }
        self.dose_profiles = dose_profiles or {}
        self.conditions_by_regimen = conditions_by_regimen or {}
        self.all_regimens = list(self.clean_table.keys())

    def random_regimen(
        self,
        min_drugs: int = 1,
        max_drugs: int | None = None,
        require_dose_profiles: bool = False,
        require_iv: bool = False,
        require_oral: bool = False,
        require_condition: bool = False,
    ) -> tuple[str, list[str]]:
        candidates = [
            name for name, drugs in self.clean_table.items()
            if len(drugs) >= min_drugs
            and (max_drugs is None or len(drugs) <= max_drugs)
            and (not require_dose_profiles or all(d in self.dose_profiles for d in drugs))
            and (not require_iv or all(
                d in self.dose_profiles and "IV" in self.dose_profiles[d]["routes"]
                for d in drugs
            ))
            and (not require_oral or any(
                d in self.dose_profiles and "PO" in self.dose_profiles[d]["routes"]
                for d in drugs
            ))
            and (not require_condition or bool(self.conditions_by_regimen.get(name)))
        ]
        if not candidates:
            raise ValueError("No regimen satisfies the requested benchmark constraints")
        name = self.rng.choice(candidates)
        return name, self.clean_table[name]

    def condition_for(self, regimen_name: str) -> str:
        conditions = self.conditions_by_regimen.get(regimen_name, [])
        if not conditions:
            raise ValueError(f"No UOTD condition association for {regimen_name!r}")
        return self.rng.choice(conditions)


# ══════════════════════════════════════════════════════════════════════
# Per-subcategory generators
# ══════════════════════════════════════════════════════════════════════

_LAST_TEMPLATE_TEXT: Optional[str] = None


def _pick_template(templates: list[str], rng: random.Random) -> str:
    """Select a template and retain its identity for the split manifest.

    The template identifier is release metadata only; it is deliberately not
    added to benchmark rows.  Recording it here lets the exporter construct a
    genuinely template-disjoint test split without trying to reverse-engineer
    a template from rendered clinical text.
    """
    global _LAST_TEMPLATE_TEXT
    selected = rng.choice(templates)
    _LAST_TEMPLATE_TEXT = selected
    return selected


def _note_type(
    rng: random.Random, subcategory: str, clinical_text: str | None = None
) -> str:
    if clinical_text:
        explicit_prefixes = {
            "Telephone encounter:": "telephone_encounter",
            "Discharge summary:": "discharge_summary",
            "Oncology consult:": "oncology_consult",
            "Infusion center note:": "nursing_note",
            "Med reconciliation:": "medication_reconciliation",
            "Progress note:": "progress_note",
        }
        for prefix, note_type in explicit_prefixes.items():
            if clinical_text.startswith(prefix):
                return note_type
    return rng.choice(NOTE_TYPES_BY_SUBCATEGORY.get(subcategory, NOTE_TYPES))


def _parse_dose_sig(dose_str: str) -> tuple[str, Optional[str]]:
    """Parse a dose string into (dose_value, dose_unit).
    Handles standard doses ('75 mg/m2') and AUC ('AUC 5').
    """
    if not dose_str:
        return (dose_str, None)
    if dose_str.upper().startswith("AUC"):
        parts = dose_str.split()
        return (parts[-1], "AUC") if len(parts) >= 2 else (dose_str, None)
    compact = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s*"
        r"(mg/m2/day|mg/m2|g/m2|mg/kg|mcg/kg|units/m2|mg|mcg|units)",
        dose_str,
        flags=re.IGNORECASE,
    )
    if compact:
        return compact.group(1), compact.group(2)
    if " " not in dose_str:
        return (dose_str, None)
    parts = dose_str.split(maxsplit=1)
    return (parts[0], parts[1])


def _has_infusion_language(template: str) -> bool:
    """Check if a template implies IV infusion administration."""
    lower = template.lower()
    return ("infuse " in lower or "infusion" in lower
            or "over {infusion_time}" in lower
            or "administer over" in lower)


def _literal_spans(text: str, surface: str) -> list[tuple[int, int]]:
    boundary_pattern = (
        r"(?<![A-Za-z0-9])" + re.escape(surface) + r"(?![A-Za-z0-9])"
    )
    exact = [
        (match.start(), match.end())
        for match in re.finditer(boundary_pattern, text)
    ]
    if exact:
        return exact
    return [
        (match.start(), match.end())
        for match in re.finditer(boundary_pattern, text, flags=re.IGNORECASE)
    ]


def _assign_offsets(sample: BenchmarkSample) -> None:
    """Consume each literal occurrence once. Event renderers already supply spans."""
    occurrences = {}
    for mention in sample.drug_mentions:
        if "start_char" in mention and "end_char" in mention:
            continue
        surface = mention["drug_surface"]
        positions = occurrences.setdefault(surface, iter(_literal_spans(sample.clinical_text, surface)))
        try:
            start, end = next(positions)
        except StopIteration:
            raise ValueError(f"{sample.sample_id}: no remaining occurrence of {surface!r}")
        mention.update(start_char=start, end_char=end, drug_surface=sample.clinical_text[start:end])


def _order_status(template: str) -> str:
    """New prescriptions and prospective orders, in single-event templates only."""
    if template.startswith("Start {drug1} today"):
        return "current"
    if template.startswith((
        "Recommend initiation", "Plan:", "Assessment/Plan:", "Oncology recommends",
        "Will proceed", "Will start", "Patient will start", "Resume ", "Initiate ",
        "The patient is scheduled", "Start ", "Administer ", "Rx:", "Give ",
        "Order:", "Orders:", "Order from clinic:", "Infuse ", "Begin ", "Prescribe ",
        "Pharmacy to dispense", "Pre-medicate ", "Patient to receive", "Pharmacy:",
        "Treatment plan:", "Verified order:", "Premedicate,", "Order for ", "Please dispense ",
        "Patient agreed to start",
    )) or "starting 24 hours" in template or "Will proceed." in template or "to be given" in template:
        return "planned"
    return "current"


def _slot_sig(template: str, info: dict, number: int = 1) -> dict:
    """Use the values rendered from this drug's own dose, route and frequency slots."""
    sig = {}
    if f"{{dose{number}}}" in template:
        sig["dose_value"], sig["dose_unit"] = _parse_dose_sig(info["dose"])
    if f"{{route{number}}}" in template or f"{{dose{number}}} IV" in template:
        sig["route"] = info["route"]
    if f"{{freq{number}}}" in template:
        sig["frequency"] = info["freq"]
    if "PRN" in template or "PRN" in sig.get("frequency", ""):
        sig["prn"] = True
    return sig


def _deduplicate_drug_mentions(sample: BenchmarkSample) -> None:
    """Merge exact duplicate annotations and fail on conflicting duplicates."""
    unique: dict[tuple[int, int, str], dict] = {}
    for mention in sample.drug_mentions:
        key = (
            mention["start_char"],
            mention["end_char"],
            mention["drug_normalized"].casefold(),
        )
        previous = unique.get(key)
        if previous is None:
            unique[key] = mention
            continue
        if previous != mention:
            raise ValueError(f"{sample.sample_id}: conflicting annotations for {key}")
    sample.drug_mentions = sorted(unique.values(), key=lambda m: m["start_char"])


def _finalize_sample(sample: BenchmarkSample) -> BenchmarkSample:
    _assign_offsets(sample)
    _deduplicate_drug_mentions(sample)
    sample.num_drugs = len({
        mention["drug_normalized"].casefold()
        for mention in sample.drug_mentions
    })
    return sample


def generate_c1_1(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C1.1 — Single drug, simple mention."""
    templates = TEMPLATES_BY_SUBCATEGORY["C1.1_single_drug_simple"]
    drug = sampler.random_oncology_drug()
    tpl = _pick_template(templates, rng)
    text = tpl.format(drug1=drug)

    dm = DrugMention(drug, drug, status=_order_status(tpl))
    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C1_CORE_MED_EXTRACTION",
        subcategory="C1.1_single_drug_simple",
        difficulty="Easy",
        drug_mentions=[dm.to_dict()],
        num_drugs=1,
        note_type=_note_type(rng, "C1.1_single_drug_simple"),
    )


def generate_c1_2(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C1.2 — Single drug with dose/route."""
    templates = TEMPLATES_BY_SUBCATEGORY["C1.2_single_drug_dose"]
    drug = sampler.random_dosed_drug()
    dose_info = sampler.random_dose(drug)
    tpl = _pick_template(templates, rng)

    # Avoid infusion language for non-IV drugs
    if _has_infusion_language(tpl) and drug not in INFUSION_TIMES:
        non_infusion = [t for t in templates if not _has_infusion_language(t)]
        tpl = _pick_template(non_infusion, rng)

    text = tpl.format(
        drug1=drug, dose1=dose_info["dose"], infusion_time=INFUSION_TIMES.get(drug),
        route1=dose_info["route"], freq1=dose_info["freq"],
    )

    sig = _slot_sig(tpl, dose_info)
    if "{infusion_time}" in tpl:
        sig["infusion_time"] = INFUSION_TIMES[drug]
    dm = DrugMention(drug, drug, status=_order_status(tpl), sig=sig)
    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C1_CORE_MED_EXTRACTION",
        subcategory="C1.2_single_drug_dose",
        difficulty="Easy",
        drug_mentions=[dm.to_dict()],
        num_drugs=1,
        note_type=_note_type(rng, "C1.2_single_drug_dose"),
    )


def generate_c1_3(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C1.3 — Two drugs mentioned together."""
    templates = TEMPLATES_BY_SUBCATEGORY["C1.3_two_drugs"]
    drug1 = sampler.random_dosed_drug()
    drug2 = sampler.random_dosed_drug()
    while drug2 == drug1:
        drug2 = sampler.random_dosed_drug()

    d1_info = sampler.random_dose(drug1)
    d2_info = sampler.random_dose(drug2)
    tpl = _pick_template(templates, rng)

    text = tpl.format(
        drug1=drug1, drug2=drug2,
        dose1=d1_info["dose"], route1=d1_info["route"],
        dose2=d2_info["dose"], route2=d2_info["route"],
    )

    dm1 = DrugMention(drug1, drug1, status=_order_status(tpl), sig=_slot_sig(tpl, d1_info))
    second_status = "planned" if tpl.startswith("Will add") else _order_status(tpl)
    dm2 = DrugMention(drug2, drug2, status=second_status, sig=_slot_sig(tpl, d2_info, 2))
    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C1_CORE_MED_EXTRACTION",
        subcategory="C1.3_two_drugs",
        difficulty="Medium",
        drug_mentions=[dm1.to_dict(), dm2.to_dict()],
        num_drugs=2,
        note_type=_note_type(rng, "C1.3_two_drugs"),
    )


def _prn_pool(sampler):
    return [d for d in PRN_DRUG_CONDITIONS if d in sampler.all_drugs
            and d in sampler.dose_profiles and d not in {"Filgrastim", "Gabapentin"}]


def generate_c1_4(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C1.4 — Supportive care medications."""
    templates = TEMPLATES_BY_SUBCATEGORY["C1.4_supportive_care"]
    tpl = _pick_template(templates, rng)

    # Use PRN_DRUG_CONDITIONS for clinically grounded drug-dose-indication pairings
    prn_drugs = _prn_pool(sampler)
    if not prn_drugs:
        raise ValueError("No compatible supportive-care drugs")

    # For premedication/prophylaxis templates, restrict to appropriate drugs
    tpl_lower = tpl.lower()
    if any(term in tpl_lower for term in ("premedication", "prophylaxis", "pre-medicate", "before treatment")):
        drug_pool = [d for d in prn_drugs if d in PREMEDICATION_APPROPRIATE]
        if not drug_pool:
            drug_pool = prn_drugs
    else:
        drug_pool = prn_drugs

    drug1_name = rng.choice(drug_pool)
    drug2_name = rng.choice(drug_pool)
    while drug2_name == drug1_name:
        drug2_name = rng.choice(drug_pool)
    drug3 = rng.choice([d for d in sampler.oncology_drugs if d not in (drug1_name, drug2_name)])

    d1_info = PRN_DRUG_CONDITIONS[drug1_name]
    d2_info = PRN_DRUG_CONDITIONS[drug2_name]

    d1_dose = rng.choice(d1_info["doses"])
    d1_route = rng.choice(d1_info["routes"])
    d2_dose = rng.choice(d2_info["doses"])
    d2_route = rng.choice(d2_info["routes"])

    text = tpl.format(
        drug1=drug1_name, drug2=drug2_name, drug3=drug3,
        dose1=d1_dose, route1=d1_route,
        dose2=d2_dose, route2=d2_route,
    )

    mentions = []
    # Extract drugs that actually appear in the rendered text
    for n, (drug, dose, route) in enumerate([
        (drug1_name, d1_dose, d1_route), (drug2_name, d2_dose, d2_route), (drug3, None, None)
    ], 1):
        if f"{{drug{n}}}" in tpl:
            sig = _slot_sig(tpl, {"dose": dose, "route": route}, n)
            mentions.append(DrugMention(drug, drug, status=_order_status(tpl), sig=sig).to_dict())
    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C1_CORE_MED_EXTRACTION",
        subcategory="C1.4_supportive_care",
        difficulty="Medium",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C1.4_supportive_care"),
    )


# ── C2 generators ─────────────────────────────────────────────────────

def generate_c2_1(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C2.1 — Full dose + route + frequency."""
    templates = TEMPLATES_BY_SUBCATEGORY["C2.1_dose_route_freq"]
    drug1 = sampler.random_dosed_drug()
    drug2 = sampler.random_dosed_drug()
    while drug2 == drug1:
        drug2 = sampler.random_dosed_drug()

    d1 = sampler.random_dose(drug1)
    d2 = sampler.random_dose(drug2)
    tpl = _pick_template(templates, rng)
    if _has_infusion_language(tpl) and drug1 not in INFUSION_TIMES:
        non_infusion = [t for t in templates if not _has_infusion_language(t)]
        tpl = _pick_template(non_infusion, rng)

    cycle_num = rng.randint(1, 8)
    cycle_day = "1"
    infusion_time = INFUSION_TIMES.get(drug1)
    num_doses = rng.randint(1, 4)

    text = tpl.format(
        drug1=drug1, drug2=drug2,
        dose1=d1["dose"], route1=d1["route"], freq1=d1["freq"],
        dose2=d2["dose"], route2=d2["route"], freq2=d2["freq"],
        cycle_num=cycle_num, cycle_day=cycle_day,
        infusion_time=infusion_time, num_doses=num_doses,
    )

    sig = _slot_sig(tpl, d1)
    if "{infusion_time}" in tpl:
        sig["infusion_time"] = infusion_time
    if "{cycle_day}" in tpl:
        sig["cycle_day"] = "Day " + cycle_day
    status = _order_status(tpl)
    mentions = [DrugMention(drug1, drug1, status=status, sig=sig).to_dict()]
    if "{drug2}" in tpl:
        mentions.append(DrugMention(drug2, drug2, status=status, sig=_slot_sig(tpl, d2, 2)).to_dict())
    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C2_ATTRIBUTES_SIG",
        subcategory="C2.1_dose_route_freq",
        difficulty="Medium",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C2.1_dose_route_freq"),
    )


def generate_c2_2(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C2.2 — Titration / taper instructions."""
    templates = TEMPLATES_BY_SUBCATEGORY["C2.2_titration_taper"]
    # Synthetic taper and escalation steps in display order
    taper_schedules = {
        "Dexamethasone": [
            ("40 mg", "20 mg", "10 mg", "10 mg"),
            ("20 mg", "10 mg", "4 mg", "4 mg"),
            ("12 mg", "8 mg", "4 mg", "4 mg"),
        ],
        "Prednisone": [
            ("60 mg", "40 mg", "20 mg", "10 mg"),
            ("40 mg", "20 mg", "10 mg", "10 mg"),
            ("80 mg", "60 mg", "40 mg", "20 mg"),
        ],
        "Methylprednisolone": [
            ("32 mg", "16 mg", "8 mg", "8 mg"),
            ("24 mg", "16 mg", "8 mg", "8 mg"),
        ],
        "Hydrocortisone": [
            ("40 mg", "30 mg", "20 mg", "10 mg"),
            ("60 mg", "40 mg", "20 mg", "10 mg"),
        ],
    }
    taper_drugs = [d for d in taper_schedules if d in sampler.all_drugs]
    if "Dexamethasone" not in taper_drugs:
        raise ValueError("Missing dexamethasone anchor for the fixed taper")

    drug1 = rng.choice(taper_drugs)
    drug2 = sampler.random_dosed_drug()
    while drug2.casefold() == drug1.casefold():
        drug2 = sampler.random_dosed_drug()

    schedule = rng.choice(taper_schedules[drug1])
    dose_high, dose_med, dose_low, increment = schedule

    d2 = sampler.random_dose(drug2)
    tpl = _pick_template(templates, rng)

    text = tpl.format(
        drug1=drug1, drug2=drug2,
        dose1_high=dose_high, dose1_med=dose_med, dose1_low=dose_low,
        dose1_increment=increment,
        route1="PO",
        dose2=d2["dose"], dose2_increment="varies",
    )

    sig_kwargs = {}
    visible_doses = sorted(
        (
            (tpl.find(placeholder), value)
            for placeholder, value in (
                ("{dose1_low}", dose_low),
                ("{dose1_med}", dose_med),
                ("{dose1_high}", dose_high),
            )
            if placeholder in tpl
        ),
        key=lambda item: item[0],
    )
    ordered_values = list(dict.fromkeys(value for _, value in visible_doses))
    if ordered_values:
        starting_dose = ordered_values[0]
        if len(ordered_values) >= 2:
            sig_kwargs["taper"] = " → ".join(ordered_values)
        dose_value, dose_unit = _parse_dose_sig(starting_dose)
        sig_kwargs["dose_value"] = dose_value
        sig_kwargs["dose_unit"] = dose_unit
    elif tpl.startswith("Dexamethasone taper"):
        sig_kwargs.update({
            "dose_value": "40",
            "dose_unit": "mg",
            "route": "PO",
            "taper": "40 mg → 20 mg → 10 mg",
        })
    if "{route1}" in tpl:
        sig_kwargs["route"] = "PO"
    if tpl.startswith("Dexamethasone taper"):
        mentions = [
            DrugMention("Dexamethasone", "Dexamethasone", sig=sig_kwargs).to_dict(),
            DrugMention(drug1, drug1, status="historical").to_dict(),
        ]
    else:
        mentions = [DrugMention(drug1, drug1, status=_order_status(tpl), sig=sig_kwargs).to_dict()]
        if "{drug2}" in tpl:
            mentions.append(DrugMention(drug2, drug2, sig=_slot_sig(tpl, d2, 2)).to_dict())
    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C2_ATTRIBUTES_SIG",
        subcategory="C2.2_titration_taper",
        difficulty="Hard",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C2.2_titration_taper"),
    )


def generate_c2_3(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C2.3 — PRN / conditional dosing."""
    templates = TEMPLATES_BY_SUBCATEGORY["C2.3_prn_conditional"]

    # Use clinically appropriate drug-condition pairings
    prn_drug_names = _prn_pool(sampler)
    tpl = _pick_template(templates, rng)
    tpl_lower = tpl.lower()
    if "for mild" in tpl_lower or "first dose is ineffective" in tpl_lower:
        pairs = [(a, b, reason) for a in prn_drug_names for b in prn_drug_names if a != b
                 for reason in PRN_DRUG_CONDITIONS[a]["conditions"]
                 if reason in PRN_DRUG_CONDITIONS[b]["conditions"]]
        drug1_name, drug2_name, d1_condition = rng.choice(pairs)
    else:
        drug1_name, drug2_name = rng.sample(prn_drug_names, 2)
        d1_condition = rng.choice(PRN_DRUG_CONDITIONS[drug1_name]["conditions"])
    d1_info = PRN_DRUG_CONDITIONS[drug1_name]
    d1_dose = rng.choice(d1_info["doses"])
    d1_route = rng.choice(d1_info["routes"])
    d1_freq = d1_info["freq"]
    d2_info = PRN_DRUG_CONDITIONS[drug2_name]
    d2_dose = rng.choice(d2_info["doses"])
    d2_route = rng.choice(d2_info["routes"])
    d2_condition = rng.choice(d2_info["conditions"])

    text = tpl.format(
        drug1=drug1_name, drug2=drug2_name,
        dose1=d1_dose, route1=d1_route, freq1=d1_freq,
        dose2=d2_dose, route2=d2_route,
        prn_reason=d2_condition if "Standing:" in tpl else d1_condition,
        prn_reason2=d2_condition,
        prn_interval=(d2_info["freq"] if "Standing:" in tpl else d1_freq).lstrip("q"),
        max_daily=rng.choice(["3 doses", "4 doses"]),
        max_doses=rng.choice(["3", "4", "6"]),
    )

    drug1_is_standing = "standing:" in tpl_lower and "prn:" in tpl_lower
    sig1_kwargs = {"prn": not drug1_is_standing}
    if "{dose1}" in tpl:
        dose_value, dose_unit = _parse_dose_sig(d1_dose)
        sig1_kwargs["dose_value"] = dose_value
        sig1_kwargs["dose_unit"] = dose_unit
    if "{route1}" in tpl:
        sig1_kwargs["route"] = d1_route
    if "{freq1}" in tpl or ("{prn_interval}" in tpl and not drug1_is_standing):
        sig1_kwargs["frequency"] = ("every " + d1_freq.lstrip("q")) if "every {" in tpl else d1_freq
    sig1 = SigFields(**sig1_kwargs)
    dm1 = DrugMention(drug_surface=drug1_name, drug_normalized=drug1_name, sig=sig1.to_dict())
    mentions = [dm1.to_dict()]
    if "{drug2}" in tpl:
        sig2_kwargs = {"prn": True}
        if "{dose2}" in tpl:
            dose_value, dose_unit = _parse_dose_sig(d2_dose)
            sig2_kwargs["dose_value"] = dose_value
            sig2_kwargs["dose_unit"] = dose_unit
        if "{route2}" in tpl:
            sig2_kwargs["route"] = d2_route
        if drug1_is_standing:
            sig2_kwargs["frequency"] = d2_info["freq"]
        sig2 = SigFields(**sig2_kwargs)
        dm2 = DrugMention(drug_surface=drug2_name, drug_normalized=drug2_name, sig=sig2.to_dict())
        mentions.append(dm2.to_dict())

    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C2_ATTRIBUTES_SIG",
        subcategory="C2.3_prn_conditional",
        difficulty="Medium",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C2.3_prn_conditional"),
    )


def generate_c2_4(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C2.4 — Duration and stop instructions."""
    templates = TEMPLATES_BY_SUBCATEGORY["C2.4_duration_stop"]
    pool = [d for d in sampler.dosed_drugs if d in sampler.oncology_drugs
            and all(" x " not in f for f in sampler.dose_profiles[d]["freq"])]
    drug1, drug2 = rng.sample(pool, 2)
    d1 = sampler.random_dose(drug1)
    durations = ["3 months", "6 months", "1 year"]
    stop_conditions = ["ANC < 500", "severe mucositis", "grade 3+ toxicity",
                       "disease progression", "patient request", "intolerable side effects"]
    stop_dates = ["03/15/2024", "06/01/2024", "the end of cycle 6"]
    # Pick values once so annotations match what appears in the text
    chosen_duration = rng.choice(durations)
    num_cycles_val = rng.randint(2, 8)
    chosen_stop_date = rng.choice(stop_dates)
    tpl = _pick_template(templates, rng)
    text = tpl.format(
        drug1=drug1, drug2=drug2,
        dose1=d1["dose"], route1=d1["route"], freq1=d1["freq"],
        duration=chosen_duration,
        num_cycles=num_cycles_val,
        stop_condition=rng.choice(stop_conditions),
        stop_date=chosen_stop_date,
    )

    # Derive sig duration from what actually appears in the rendered text
    if "{num_cycles}" in tpl and "{duration}" not in tpl:
        sig_duration = f"{num_cycles_val} cycles"
    elif "until disease progression" in tpl:
        sig_duration = "until disease progression or unacceptable toxicity"
    elif "{stop_date}" in tpl and "{duration}" not in tpl:
        sig_duration = f"until {chosen_stop_date}"
    else:
        sig_duration = chosen_duration

    sig_kwargs = {"duration": sig_duration}
    if "{dose1}" in tpl:
        dv, du = _parse_dose_sig(d1["dose"])
        sig_kwargs["dose_value"] = dv
        sig_kwargs["dose_unit"] = du
    if "{route1}" in tpl:
        sig_kwargs["route"] = d1["route"]
    if "{freq1}" in tpl:
        sig_kwargs["frequency"] = d1["freq"]
        if "PRN" in d1["freq"]:
            sig_kwargs["prn"] = True
    sig = SigFields(**sig_kwargs)
    dm1 = DrugMention(drug1, drug1, status=_order_status(tpl), sig=sig.to_dict())
    mentions = [dm1.to_dict()]
    if "{drug2}" in tpl:
        dm2 = DrugMention(drug2, drug2, status="planned")
        mentions.append(dm2.to_dict())

    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C2_ATTRIBUTES_SIG",
        subcategory="C2.4_duration_stop",
        difficulty="Medium",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C2.4_duration_stop"),
    )


# ── C3 generators ─────────────────────────────────────────────────────

def generate_c4_1(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C4.1 — Discontinued / on hold."""
    templates = TEMPLATES_BY_SUBCATEGORY["C4.1_discontinued_hold"]
    drug1 = sampler.random_dosed_drug()
    drug2 = sampler.random_dosed_drug()
    while drug2 == drug1:
        drug2 = sampler.random_dosed_drug()

    d1 = sampler.random_dose(drug1)
    reasons = [
        "neutropenia", "thrombocytopenia", "nausea/vomiting", "peripheral neuropathy",
        "hepatotoxicity", "nephrotoxicity", "mucositis", "infection",
        "patient intolerance", "disease progression", "elevated LFTs",
        "grade 3 diarrhea", "pancytopenia", "cardiac toxicity",
    ]
    tpl = _pick_template(templates, rng)

    d2_info = sampler.random_dose(drug2)
    text = tpl.format(
        drug1=drug1, drug2=drug2,
        dose1_low=d1["dose"], dose2=d2_info["dose"],
        route2=d2_info["route"],
        reason=rng.choice(reasons),
        stop_date=f"0{rng.randint(1,9)}/{rng.randint(10,28)}/2024",
        cycle_num=rng.randint(1, 6),
    )

    # Derive status from template semantics instead of random assignment
    tpl_lower = tpl.lower()
    hold_keywords = ["hold", "held", "holding", "withheld", "temporarily"]
    if "re-initiated" in tpl_lower:
        status = DrugStatus.CURRENT.value
    elif any(kw in tpl_lower for kw in hold_keywords):
        status = DrugStatus.HOLD.value
    else:
        status = DrugStatus.DISCONTINUED.value
    sig = _slot_sig(tpl.replace("{dose1_low}", "{dose1}"), d1)
    dm1 = DrugMention(drug1, drug1, status=status, sig=sig)
    mentions = [dm1.to_dict()]
    if "{drug2}" in tpl:
        replacement = "planned" if "start {drug2}" in tpl or "begin {drug2}" in tpl else "current"
        dm2 = DrugMention(drug2, drug2, status=replacement, sig=_slot_sig(tpl, d2_info, 2))
        mentions.append(dm2.to_dict())

    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C4_CONTEXT_SAFETY",
        subcategory="C4.1_discontinued_hold",
        difficulty="Medium",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C4.1_discontinued_hold"),
    )


def generate_c4_2(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C4.2 — Allergy / adverse drug reaction."""
    templates = TEMPLATES_BY_SUBCATEGORY["C4.2_allergy_adr"]
    drug1 = sampler.random_adr_drug()
    drug2 = sampler.random_dosed_drug()
    while drug2 == drug1:
        drug2 = sampler.random_dosed_drug()

    if drug1 in ADVERSE_REACTIONS:
        reaction = rng.choice(ADVERSE_REACTIONS[drug1])
    else:
        reaction = rng.choice(["rash", "anaphylaxis", "hives", "nausea/vomiting",
                                "angioedema", "bronchospasm"])

    reaction2 = rng.choice(["rash", "hives", "itching"])
    tpl = _pick_template(templates, rng)
    if "allerg" in tpl.lower():
        reaction = rng.choice(["rash", "hives", "itching"])
    text = tpl.format(
        drug1=drug1, drug2=drug2,
        reaction=reaction, reaction2=reaction2,
        cycle_num=rng.randint(1, 6),
    )

    # Separate explicit allergy language from broader adverse-event language.
    drug2_is_allergy = "{reaction2}" in tpl
    allergy_cues = [
        "allerg", "hypersensitivity", "anaphylactic"
    ]
    drug1_is_allergy = any(cue in tpl.casefold() for cue in allergy_cues) or (
        "{reaction}" in tpl and reaction.startswith(("anaphylaxis", "hypersensitivity"))
    )
    drug1_status = "historical" if tpl.startswith(("History of", "Patient developed", "Patient reports prior")) else "unknown"
    if "{reaction}" in tpl:
        adverse_event = reaction
    elif "anaphylactic reaction" in tpl.casefold():
        adverse_event = "anaphylactic reaction"
    elif "hypersensitivity" in tpl.casefold():
        adverse_event = "hypersensitivity"
    else:
        adverse_event = None

    dm1 = DrugMention(
        drug_surface=drug1,
        drug_normalized=drug1,
        allergy=drug1_is_allergy,
        adverse_event=adverse_event,
        status=drug1_status,
    )
    mentions = [dm1.to_dict()]
    if tpl.count("{drug1}") == 2:
        status = "discontinued" if "{drug1} discontinued" in tpl else "historical"
        mentions.append(DrugMention(drug1, drug1, status=status, allergy=drug1_is_allergy,
                                    adverse_event=reaction if status == "historical" else None).to_dict())
    if drug2_is_allergy:
        mentions.append(DrugMention(drug2, drug2, allergy=True, adverse_event=reaction2,
                                    status="unknown").to_dict())
    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C4_CONTEXT_SAFETY",
        subcategory="C4.2_allergy_adr",
        difficulty="Medium",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C4.2_allergy_adr"),
    )


def generate_c4_3(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C4.3 — Negated drug mentions."""
    templates = TEMPLATES_BY_SUBCATEGORY["C4.3_negated"]
    drug1 = sampler.random_dosed_drug()
    drug2 = sampler.random_dosed_drug()
    while drug2 == drug1:
        drug2 = sampler.random_dosed_drug()

    reasons = [
        "renal insufficiency", "cardiac history", "prior hypersensitivity",
        "poor performance status", "patient preference", "drug interaction",
        "age > 80", "comorbidities", "insurance denial",
    ]

    tpl = _pick_template(templates, rng)
    text = tpl.format(
        drug1=drug1, drug2=drug2,
        reason=rng.choice(reasons),
    )

    dm1 = DrugMention(drug_surface=drug1, drug_normalized=drug1, negated=True,
                       status=DrugStatus.UNKNOWN.value)
    mentions = [dm1.to_dict()]
    if "{drug2}" in tpl:
        dm2 = DrugMention(drug_surface=drug2, drug_normalized=drug2, negated=False)
        mentions.append(dm2.to_dict())

    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C4_CONTEXT_SAFETY",
        subcategory="C4.3_negated",
        difficulty="Hard",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C4.3_negated"),
    )


def generate_c5_1(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C5.1 — Abbreviations / shortened forms."""
    templates = TEMPLATES_BY_SUBCATEGORY["C5.1_abbreviations"]
    tpl = _pick_template(templates, rng)
    force_iv = " IV" in tpl or "infus" in tpl.casefold()
    abbrevs = [
        (abbreviation, sampler.by_casefold[generic.casefold()])
        for abbreviation, generic in DRUG_ABBREVIATIONS.items()
        if generic.casefold() in sampler.by_casefold
        and sampler.by_casefold[generic.casefold()] in sampler.dose_profiles
        and (
            not force_iv
            or "IV" in sampler.dose_profiles[
                sampler.by_casefold[generic.casefold()]
            ]["routes"]
        )
    ]
    rng.shuffle(abbrevs)

    abbrev1, generic1 = abbrevs[0]
    abbrev2, generic2 = next(pair for pair in abbrevs if pair[1] != generic1)

    d1 = sampler.random_dose(generic1, required_route="IV" if force_iv else None)
    d2 = sampler.random_dose(generic2, required_route="IV" if force_iv else None)
    text = tpl.format(
        drug_abbrev=abbrev1, drug_abbrev2=abbrev2,
        dose1=d1["dose"], route1=d1["route"], freq1=d1["freq"],
        dose2=d2["dose"], route2=d2["route"],
    )

    # Determine status based on template context
    dm1_status = _order_status(tpl)
    dm2_status = "planned" if "to follow" in tpl or "Start {drug_abbrev2}" in tpl else "current"
    if "D/C {drug_abbrev}" in tpl:
        dm1_status = DrugStatus.DISCONTINUED.value
    if "held" in tpl.lower():
        dm2_status = DrugStatus.HOLD.value

    dm1 = DrugMention(drug_surface=abbrev1, drug_normalized=generic1, status=dm1_status, sig=_slot_sig(tpl, d1))
    mentions = [dm1.to_dict()]
    if "{drug_abbrev2}" in tpl:
        dm2 = DrugMention(drug_surface=abbrev2, drug_normalized=generic2, status=dm2_status, sig=_slot_sig(tpl, d2, 2))
        mentions.append(dm2.to_dict())

    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C5_NOISE_AMBIGUITY",
        subcategory="C5.1_abbreviations",
        difficulty="Hard",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C5.1_abbreviations"),
    )


def generate_c5_2(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C5.2 — Brand name usage."""
    templates = TEMPLATES_BY_SUBCATEGORY["C5.2_brand_names"]

    # Use explicit BRAND_NAME_MAP for reliable brand→generic pairing
    brand_pairs = [
        (brand, sampler.by_casefold[generic.casefold()])
        for brand, generic in BRAND_NAME_MAP.items()
        if generic.casefold() in sampler.by_casefold
        and sampler.by_casefold[generic.casefold()] in sampler.dose_profiles
    ]
    rng.shuffle(brand_pairs)

    brand1, drug1 = brand_pairs[0]
    brand2, drug2 = brand_pairs[1] if len(brand_pairs) > 1 else brand_pairs[0]
    while drug2 == drug1 and len(brand_pairs) > 1:
        brand2, drug2 = rng.choice(brand_pairs)

    d1 = sampler.random_dose(drug1)
    d2 = sampler.random_dose(drug2)
    infusion_time = INFUSION_TIMES.get(drug1)
    tpl = _pick_template(templates, rng)

    # Avoid infusion templates for non-IV drugs
    if _has_infusion_language(tpl) and drug1 not in INFUSION_TIMES:
        non_infusion = [t for t in templates if not _has_infusion_language(t)]
        tpl = _pick_template(non_infusion, rng)

    text = tpl.format(
        brand_name=brand1, brand_name2=brand2,
        drug1_generic=drug1, drug2_generic=drug2,
        dose1=d1["dose"], route1=d1["route"], freq1=d1["freq"],
        dose2=d2["dose"], route2=d2["route"],
        infusion_time=infusion_time,
    )

    switching = tpl.startswith("Switch from")
    mentions = []
    for n, (brand, drug, dose) in enumerate(((brand1, drug1, d1), (brand2, drug2, d2)), 1):
        if n == 2 and "{brand_name2}" not in tpl:
            continue
        status = ("discontinued" if n == 1 else "planned") if switching else _order_status(tpl)
        sig = _slot_sig(tpl, dose, n)
        if "{infusion_time}" in tpl:
            sig["infusion_time"] = infusion_time
        if "{drug1_generic}" in tpl:
            mentions.append(DrugMention(brand, drug, status=status).to_dict())
            brand = drug
        mentions.append(DrugMention(brand, drug, status=status, sig=sig).to_dict())
    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C5_NOISE_AMBIGUITY",
        subcategory="C5.2_brand_names",
        difficulty="Medium",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C5.2_brand_names"),
    )


def generate_c5_3(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """C5.3 — Misspellings / typos."""
    templates = TEMPLATES_BY_SUBCATEGORY["C5.3_misspellings"]
    tpl = _pick_template(templates, rng)
    force_iv = " IV" in tpl or "infus" in tpl.casefold()
    misspell_drugs = [
        name for name in MISSPELLING_PATTERNS
        if name.casefold() in sampler.by_casefold
        and sampler.by_casefold[name.casefold()] in sampler.dose_profiles
        and (
            not force_iv
            or "IV" in sampler.dose_profiles[
                sampler.by_casefold[name.casefold()]
            ]["routes"]
        )
    ]

    drug1_correct = rng.choice(misspell_drugs)
    drug1_misspelled = rng.choice(MISSPELLING_PATTERNS[drug1_correct])

    drug2_correct = rng.choice(misspell_drugs)
    while drug2_correct == drug1_correct:
        drug2_correct = rng.choice(misspell_drugs)
    drug2_misspelled = rng.choice(MISSPELLING_PATTERNS[drug2_correct])

    drug2_clean = rng.choice([d for d in sampler.dosed_drugs if d.casefold() != drug1_correct.casefold()])

    d1 = sampler.random_dose(
        sampler.by_casefold[drug1_correct.casefold()],
        required_route="IV" if force_iv else None,
    )
    duration = rng.choice(["3 months", "6 months"])
    text = tpl.format(
        drug_misspelled=drug1_misspelled,
        drug_misspelled2=drug2_misspelled,
        drug2=drug2_clean,
        dose1=d1["dose"], route1=d1["route"], freq1=d1["freq"],
        duration=duration,
    )

    sig = _slot_sig(tpl, d1)
    if "{duration}" in tpl:
        sig["duration"] = duration
    dm1 = DrugMention(drug1_misspelled, sampler.by_casefold[drug1_correct.casefold()],
                      status=_order_status(tpl), sig=sig)
    mentions = [dm1.to_dict()]
    if "{drug_misspelled2}" in tpl:
        dm2 = DrugMention(drug_surface=drug2_misspelled, drug_normalized=sampler.by_casefold[drug2_correct.casefold()])
        mentions.append(dm2.to_dict())
    elif "{drug2}" in tpl:
        dm2 = DrugMention(drug_surface=drug2_clean, drug_normalized=drug2_clean)
        mentions.append(dm2.to_dict())

    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}",
        clinical_text=text,
        category="C5_NOISE_AMBIGUITY",
        subcategory="C5.3_misspellings",
        difficulty="Very Hard",
        drug_mentions=mentions,
        num_drugs=len(mentions),
        note_type=_note_type(rng, "C5.3_misspellings"),
    )


def generate_c5_4(sampler: DrugSampler, rng: random.Random, idx: int) -> BenchmarkSample:
    """Noisy notes use named slots so the lab and medication lists can be interleaved."""
    subcategory = "C5.4_high_noise"
    tpl = _pick_template(TEMPLATES_BY_SUBCATEGORY[subcategory], rng)
    roles = {"active": "current", "other": "current", "prior": "historical", "held": "hold",
             "stopped": "discontinued", "allergy": "unknown", "future": "planned", "next": "planned"}
    iv = " IV" in tpl
    pool = [d for d in sampler.dosed_drugs if d not in HIGH_NOISE_DRUGS]
    active = rng.choice([d for d in pool if not iv or "IV" in sampler.dose_profiles[d]["routes"]])
    pool.remove(active)
    names = dict(zip(roles, [active] + rng.sample(pool, len(roles) - 1)))
    info = sampler.random_dose(active, "IV" if iv else None)
    text = tpl.format(**names, **info, cycle=rng.randint(1, 8), age=rng.randint(35, 82), ecog=rng.randrange(3))
    mentions = []
    for role, status in roles.items():
        if "{" + role + "}" not in tpl:
            continue
        drug = names[role]
        sig = None
        if role == "active" and "{dose}" in tpl:
            sig = _slot_sig("{dose1} {route1}", info)
        mentions.append(DrugMention(drug, drug, status=status, sig=sig, allergy=role == "allergy",
                                    adverse_event="rash" if role == "allergy" else None).to_dict())
    for drug in sorted(HIGH_NOISE_DRUGS):
        if _literal_spans(tpl, drug):
            mentions.append(DrugMention(drug, sampler.by_casefold[drug.casefold()]).to_dict())
    return BenchmarkSample(sample_id=f"ONCORX-{idx:04d}", clinical_text=text,
                           category="C5_NOISE_AMBIGUITY", subcategory=subcategory,
                           difficulty="Very Hard", drug_mentions=mentions,
                           num_drugs=len(mentions), note_type=_note_type(rng, subcategory, text))


GENERATOR_MAP = {
    "C1.1_single_drug_simple":  "c1_1",
    "C1.2_single_drug_dose":    "c1_2",
    "C1.3_two_drugs":           "c1_3",
    "C1.4_supportive_care":     "c1_4",
    "C2.1_dose_route_freq":     "c2_1",
    "C2.2_titration_taper":     "c2_2",
    "C2.3_prn_conditional":     "c2_3",
    "C2.4_duration_stop":       "c2_4",
    "C3.1_multi_drug_explicit": "c3_1",
    "C3.2_regimen_acronym_only":"c3_2",
    "C3.3_regimen_partial":     "c3_3",
    "C3.4_cycles_lines_intent": "c3_4",
    "C4.1_discontinued_hold":   "c4_1",
    "C4.2_allergy_adr":         "c4_2",
    "C4.3_negated":             "c4_3",
    "C4.4_med_history_conflict":"c4_4",
    "C5.1_abbreviations":       "c5_1",
    "C5.2_brand_names":         "c5_2",
    "C5.3_misspellings":        "c5_3",
    "C5.4_high_noise":          "c5_4",
}


def generate_dataset(
    dry_run: bool = False, output_dir: Path = OUTPUT_DIR
) -> list[dict]:
    """Generate the full benchmark dataset."""
    rng = random.Random(RANDOM_SEED)

    # Load knowledge bases
    print("Loading knowledge bases...")
    drug_table = load_drug_table(DRUG_TABLE_PATH)
    regimen_table = load_regimen_table(REGIMEN_TABLE_PATH)
    conditions = load_conditions(CONDITIONS_PATH)
    conditions_by_regimen = load_conditions_by_regimen(
        CONDITIONS_PATH, REGIMEN_TABLE_PATH
    )

    print(f"  Drugs:     {len(drug_table):,}")
    print(f"  Regimens:  {len(regimen_table):,}")
    print(f"  Conditions: {len(conditions):,}")

    sampler = DrugSampler(drug_table, rng)
    drug_names_set = {d.lower() for d in drug_table.keys()} | {d.lower() for d in ONCOLOGY_DRUGS}
    reg_sampler = RegimenSampler(
        regimen_table,
        rng,
        drug_names_set,
        dose_profiles=sampler.dose_profiles,
        conditions_by_regimen=conditions_by_regimen,
    )

    samples: list[dict] = []
    template_assignments: list[dict] = []
    seen_texts: set[str] = set()
    sample_idx = 1
    MAX_RETRIES = 100  # retries to avoid duplicates

    def _call_generator(gen_key, idx):
        if gen_key == "c1_1":
            return generate_c1_1(sampler, rng, idx)
        elif gen_key == "c1_2":
            return generate_c1_2(sampler, rng, idx)
        elif gen_key == "c1_3":
            return generate_c1_3(sampler, rng, idx)
        elif gen_key == "c1_4":
            return generate_c1_4(sampler, rng, idx)
        elif gen_key == "c2_1":
            return generate_c2_1(sampler, rng, idx)
        elif gen_key == "c2_2":
            return generate_c2_2(sampler, rng, idx)
        elif gen_key == "c2_3":
            return generate_c2_3(sampler, rng, idx)
        elif gen_key == "c2_4":
            return generate_c2_4(sampler, rng, idx)
        elif gen_key == "c3_1":
            return generate_c3_1(sampler, reg_sampler, conditions, rng, idx)
        elif gen_key == "c3_2":
            return generate_c3_2(reg_sampler, conditions, rng, idx)
        elif gen_key == "c3_3":
            return generate_c3_3(sampler, reg_sampler, rng, idx)
        elif gen_key == "c3_4":
            return generate_c3_4(reg_sampler, conditions, rng, idx)
        elif gen_key == "c4_1":
            return generate_c4_1(sampler, rng, idx)
        elif gen_key == "c4_2":
            return generate_c4_2(sampler, rng, idx)
        elif gen_key == "c4_3":
            return generate_c4_3(sampler, rng, idx)
        elif gen_key == "c4_4":
            return generate_c4_4(sampler, reg_sampler, conditions, rng, idx)
        elif gen_key == "c5_1":
            return generate_c5_1(sampler, rng, idx)
        elif gen_key == "c5_2":
            return generate_c5_2(sampler, rng, idx)
        elif gen_key == "c5_3":
            return generate_c5_3(sampler, rng, idx)
        elif gen_key == "c5_4":
            return generate_c5_4(sampler, rng, idx)
        return None

    for cat_code, cat_info in CATEGORY_DISTRIBUTION.items():
        for subcat_code, subcat_info in cat_info["subcategories"].items():
            target_count = subcat_info["count"]
            gen_key = GENERATOR_MAP[subcat_code]
            generated = 0

            print(f"  Generating {subcat_code} ({target_count} samples)...", end=" ", flush=True)

            for _ in range(target_count):
                sample = None
                for _attempt in range(MAX_RETRIES):
                    candidate = _call_generator(gen_key, sample_idx)
                    if candidate is None:
                        raise RuntimeError(f"No generator registered for {subcat_code}")
                    while "  " in candidate.clinical_text:
                        candidate.clinical_text = candidate.clinical_text.replace("  ", " ")
                    candidate = _finalize_sample(candidate)
                    text_key = candidate.clinical_text.strip().casefold()
                    if text_key not in seen_texts:
                        sample = candidate
                        seen_texts.add(text_key)
                        break
                if sample is None:
                    raise RuntimeError(
                        f"Could not produce a unique sample for {subcat_code} "
                        f"after {MAX_RETRIES} attempts"
                    )

                if _LAST_TEMPLATE_TEXT is None:
                    raise RuntimeError(
                        f"Generator for {subcat_code} did not record a template"
                    )
                try:
                    template_index = TEMPLATES_BY_SUBCATEGORY[subcat_code].index(
                        _LAST_TEMPLATE_TEXT
                    )
                except ValueError as exc:
                    raise RuntimeError(
                        f"Selected template is not registered for {subcat_code}"
                    ) from exc

                template_assignments.append({
                    "sample_id": sample.sample_id,
                    "subcategory": subcat_code,
                    "template_id": f"{subcat_code}:{template_index:03d}",
                    "template_sha256": hashlib.sha256(
                        _LAST_TEMPLATE_TEXT.encode("utf-8")
                    ).hexdigest(),
                })

                samples.append(sample.to_dict())
                sample_idx += 1
                generated += 1

            print(f"done ({generated}/{target_count})")

    print(f"\nTotal samples generated: {len(samples)}")
    expected_total = sum(
        category["total"] for category in CATEGORY_DISTRIBUTION.values()
    )
    if len(samples) != expected_total:
        raise RuntimeError(
            f"Generated {len(samples)} samples; expected {expected_total}"
        )

    if not dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)
        out_jsonl = output_dir / "oncorx_bench.jsonl"
        with open(out_jsonl, "w", encoding="utf-8") as f:
            for s in samples:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        print(f"Written to: {out_jsonl}")

        # Also write category stats
        stats = {}
        for s in samples:
            cat = s["category"]
            subcat = s["subcategory"]
            stats.setdefault(cat, {})
            stats[cat].setdefault(subcat, 0)
            stats[cat][subcat] += 1

        stats_path = output_dir / "generation_stats.json"
        with open(stats_path, "w") as f:
            json.dump(stats, f, indent=2)
        print(f"Stats written to: {stats_path}")

        template_catalog_bytes = json.dumps(
            TEMPLATES_BY_SUBCATEGORY,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        assignment_manifest = {
            "schema_version": 1,
            "random_seed": RANDOM_SEED,
            "template_catalog_sha256": hashlib.sha256(
                template_catalog_bytes
            ).hexdigest(),
            "num_templates": sum(
                len(items) for items in TEMPLATES_BY_SUBCATEGORY.values()
            ),
            "num_assignments": len(template_assignments),
            "assignments": template_assignments,
        }
        assignment_path = output_dir / "template_assignments.json"
        with open(assignment_path, "w", encoding="utf-8") as f:
            json.dump(assignment_manifest, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"Template assignments written to: {assignment_path}")

    return samples


# ══════════════════════════════════════════════════════════════════════
# CLI
# ══════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate OncoRx-Bench dataset")
    parser.add_argument("--dry-run", action="store_true", help="Print stats only")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    generate_dataset(dry_run=args.dry_run, output_dir=args.output_dir)
