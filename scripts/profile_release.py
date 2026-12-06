#!/usr/bin/env python3
"""Compute the dataset profile from the canonical JSONL file."""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dataset_config import OUTPUT_DIR  # noqa: E402
from templates import TEMPLATES_BY_SUBCATEGORY  # noqa: E402


def _load_jsonl(path: Path) -> list[dict]:
    with open(path, "r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def build_profile(input_path: Path) -> dict:
    rows = _load_jsonl(input_path)
    with open(ROOT / "data" / "knowledge" / "provenance.json", "r", encoding="utf-8") as handle:
        knowledge_provenance = json.load(handle)
    drug_mentions = [mention for row in rows for mention in row["drug_mentions"]]
    regimen_mentions = [
        mention for row in rows for mention in row["regimen_mentions"]
    ]
    term_counts = [len(row["clinical_text"].split()) for row in rows]

    category_rows: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        category_rows[row["category"].split("_", 1)[0]].append(row)

    per_category = {}
    for category in ("C1", "C2", "C3", "C4", "C5"):
        subset = category_rows[category]
        subset_drugs = [m for row in subset for m in row["drug_mentions"]]
        subset_regimens = [m for row in subset for m in row["regimen_mentions"]]
        subcategories = {row["subcategory"] for row in subset}
        per_category[category] = {
            "rows": len(subset),
            "template_pool": sum(
                len(TEMPLATES_BY_SUBCATEGORY[subcategory])
                for subcategory in subcategories
            ),
            "mean_whitespace_terms": round(
                statistics.fmean(
                    len(row["clinical_text"].split()) for row in subset
                ),
                1,
            ),
            "drug_objects": len(subset_drugs),
            "sig_objects": sum(bool(m.get("sig")) for m in subset_drugs),
            "regimen_objects": len(subset_regimens),
        }

    profile = {
        "canonical_jsonl_sha256": _sha256(input_path),
        "samples": len(rows),
        "configured_note_types_observed": len({row["note_type"] for row in rows}),
        "categories": len({row["category"] for row in rows}),
        "subcategories": len({row["subcategory"] for row in rows}),
        "templates_configured": sum(
            len(values) for values in TEMPLATES_BY_SUBCATEGORY.values()
        ),
        "drug_objects": len(drug_mentions),
        "status_distribution": dict(Counter(m["status"] for m in drug_mentions)),
        "uncertain_drug_objects": sum(m["uncertain"] for m in drug_mentions),
        "uncertain_rows": sum(any(m["uncertain"] for m in r["drug_mentions"]) for r in rows),
        "signature_fields": dict(Counter(key for m in drug_mentions for key in m.get("sig", {}))),
        "explicit_drug_objects": sum(
            mention["evidence_type"] == "explicit_surface"
            for mention in drug_mentions
        ),
        "regimen_inference_drug_objects": sum(
            mention["evidence_type"] == "regimen_inference"
            for mention in drug_mentions
        ),
        "unique_normalized_drugs": len({
            mention["drug_normalized"].casefold()
            for mention in drug_mentions
        }),
        "unique_evidence_surfaces_exact": len({
            mention["drug_surface"] for mention in drug_mentions
        }),
        "unique_explicit_drug_surfaces_exact": len({
            mention["drug_surface"]
            for mention in drug_mentions
            if mention["evidence_type"] == "explicit_surface"
        }),
        "unique_regimen_inference_surfaces_exact": len({
            mention["drug_surface"]
            for mention in drug_mentions
            if mention["evidence_type"] == "regimen_inference"
        }),
        "sig_objects": sum(bool(mention.get("sig")) for mention in drug_mentions),
        "regimen_objects": len(regimen_mentions),
        "unique_normalized_regimens": len({
            mention["regimen_normalized"].casefold()
            for mention in regimen_mentions
        }),
        "component_assignments": sum(
            len(mention["components_normalized"])
            for mention in regimen_mentions
        ),
        "unique_components": len({
            component.casefold()
            for mention in regimen_mentions
            for component in mention["components_normalized"]
        }),
        "mean_whitespace_terms": round(statistics.fmean(term_counts), 1),
        "median_whitespace_terms": statistics.median(term_counts),
        "difficulty_distribution": dict(Counter(
            row["difficulty"] for row in rows
        )),
        "note_type_distribution": dict(Counter(
            row["note_type"] for row in rows
        )),
        "category_profile": per_category,
        "knowledge_view_rows": {
            filename: details["rows"]
            for filename, details in knowledge_provenance["outputs"].items()
        },
    }
    return profile


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=OUTPUT_DIR / "oncorx_bench.jsonl")
    parser.add_argument("--output", type=Path, default=OUTPUT_DIR / "dataset_profile.json")
    args = parser.parse_args()

    profile = build_profile(args.input)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(profile, handle, indent=2, sort_keys=True, ensure_ascii=False)
        handle.write("\n")
    print(f"Profile: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
