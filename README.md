# OncoRx-Bench

OncoRx-Bench pairs 2,000 synthetic oncology notes with medication and regimen annotations. The benchmark covers five challenge categories, from finding a single drug name to separating past treatment from a tentative prescription.

[Download the dataset](https://huggingface.co/datasets/AbhishekShivanna/oncorx-bench) · [Annotation guide](docs/ANNOTATIONS.md) · [Reproduce the files](docs/REPRODUCIBILITY.md)

## Data

| Challenge category | Train | Test |
| --- | ---: | ---: |
| Medication names and combinations | 480 | 120 |
| Doses, routes and schedules | 360 | 90 |
| Regimen components, cycles and treatment lines | 360 | 90 |
| Medication history and safety | 240 | 60 |
| Abbreviations, spelling variants and noisy notes | 160 | 40 |
| **Total** | **1,600** | **400** |

Each of the 20 subcategories has an 80/20 split. Of the 324 source templates, 260 appear in training and 60 in testing. Four were unused. No template occurs in both splits. Drugs and regimens can recur across splits.

The [full JSONL](output/oncorx_bench.jsonl) and the [train](output/oncorx_bench_train.jsonl) and [test](output/oncorx_bench_test.jsonl) files use the same schema. The CSV exports are in [output](output/). The [profile](output/dataset_profile.json) reports 3,148 drug objects, 152 distinct normalized drugs, 1,067 signatures and 360 regimen objects.

## Reading the labels

Each row contains an ID, clinical text, category, subcategory, difficulty, note type, drug mentions, regimen mentions and a count of distinct normalized drugs. Offsets are zero-based. The end offset is exclusive.

ONCORX-1401 reads “Received carboplatin today as part of CE.” The carboplatin annotation points to the written name. The etoposide annotation points to CE. Its status is `unknown` because the note does not say whether the patient received etoposide that day.

* `explicit_surface` covers 2,528 targets, including brands, abbreviations and spelling variants. A drug list stays a list, even when a parenthetical acronym repeats the complete combination.
* `regimen_inference` covers 620 targets. The generator expands a supported identifier only for components missing from that event. The identifier supplies the evidence span.
* A drug can occur more than once with different statuses. Each occurrence keeps its own attributes. `num_drugs` counts distinct case-folded normalized names.
* `planned` covers future starts and new orders. “Now starting” is current. Uncertainty is a separate flag. C4.4 includes 15 uncertain notes in training and five in testing.

## Reproduction

The generator and validator use the Python standard library. Run these commands from the repository root with CPython 3.9.6.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/reproduce_release.py --check
python3 scripts/build_uotd_inputs.py --check
```

The second command rebuilds every release file in a temporary directory and compares bytes. The third downloads the pinned upstream files and checks the local knowledge tables. See the [release manifest](output/release_manifest.json) for hashes and the [split manifest](output/split_manifest.json) for template assignments and uncertainty counts.

## Sources and limits

The [knowledge tables](data/knowledge/) derive from the [Unified Oncology Treatment Database](https://github.com/shivanna-ornl/unified-oncology-treatment-database/tree/e4ba3722b5505cfa587b30032b8896d86baf8092). They contain 241 drug anchors, 472 regimen names, 20 aliases and 804 condition associations. The alias mappings are specific to this vocabulary.

These notes contain no patient records. Automated checks cover text evidence, annotation consistency and reproducibility. Clinical reviewers have not adjudicated every combination, indication, dose or schedule. See [data quality](docs/DATA_QUALITY.md) and [redistribution terms](DATA_NOTICE.md).

Claude and Codex assisted with early code, templates and configuration.
