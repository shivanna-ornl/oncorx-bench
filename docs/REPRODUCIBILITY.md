# Reproducing OncoRx-Bench

## Exact benchmark release

Use CPython 3.9.6. The release scripts require only the standard library.
Run the following command from the repository root.

```bash
python3 scripts/reproduce_release.py --check
```

The command verifies the knowledge table hashes and rebuilds all 2,000 notes
in a temporary directory. It validates the annotations, creates the
template-disjoint split of 1,600 training and 400 test notes, and computes the
dataset profile and file hashes. It exits with an error if any rebuilt file
differs from its counterpart in `output/`.

To regenerate the files and check the result, run these commands.

```bash
python3 scripts/reproduce_release.py
python3 scripts/reproduce_release.py --check
python3 -m unittest discover -s tests -v
```

[The dataset profile](../output/dataset_profile.json) summarizes the canonical
JSONL file. [The release manifest](../output/release_manifest.json) records
the seed, Python version, UOTD lineage, source and output hashes, validation
results, split policy and summary counts.

## Rebuilding the knowledge views from UOTD

The adapter pins UOTD commit
`e4ba3722b5505cfa587b30032b8896d86baf8092`, verifies the production-table and
release-metadata SHA-256 values, and fails on any source mismatch. With a local
checkout at that commit:

```bash
python3 scripts/build_uotd_inputs.py --uotd-dir /path/to/uotd --check
python3 scripts/reproduce_release.py --uotd-dir /path/to/uotd --check
```

Omitting `--uotd-dir` from the adapter downloads only the pinned, hash-verified
files and rebuild-checks the committed views:

```bash
python3 scripts/build_uotd_inputs.py --check
```

UOTD structural QA does not establish clinical correctness of regimen
components. The OncoRx adapter therefore uses a fail-closed lexical eligibility
projection, requires at least two directly linked components supported by the
canonical regimen name, quarantines incomplete explicit names, and records all
2,151 decisions in `regimen_projection_audit.csv`.

## What is and is not reproduced

The commands reproduce the released benchmark exactly from checked-in views
and independently reproduce those views from the pinned public UOTD production
tables. Reconstructing UOTD from raw upstream sources may require separately
licensed snapshots. Public availability of derived files does not supersede
upstream terms; see `DATA_NOTICE.md`.
