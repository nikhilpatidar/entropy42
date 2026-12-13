# Reproducibility

## Dataset seeds

Each experiment uses a distinct seed range to prevent data reuse across phases:

| Experiment | Seed range | Case file |
|---|---|---|
| E20 | 7, 11, 23, 31, 41, 53 (config) + held-out | `datasets/e20_test.json` |
| E21 | Scaling specs | `datasets/e21_scaling_specs.json` |
| E22 | Interventions | `datasets/e22_interventions.json` |
| E23 | >= 80,000 | `datasets/e23_cases.json` |
| E24-A | >= 96,000 | `datasets/e24a_cases.json` |
| E24-B | >= 98,000 | `datasets/e24b_cases.json` |
| E24-Selection | >= 99,000 | `datasets/e24_selector_cases.json` |

Protocol hashes are recorded in `datasets/*_protocol_hash.txt` and are frozen before any API
call.

## Protocol hashes

Each case set has a SHA-256 protocol hash computed at build time. The hash covers the case
definitions, questions, expected answers, and generation parameters. These hashes are
committed and serve as the integrity check: if a case file changes, the hash changes.

## Where artifacts live

- **Trial stores:** `results/live/*.trials.jsonl` -- one JSON object per trial, append-only.
- **Attempt logs:** `results/live/attempts/*.attempts.jsonl` -- HTTP attempt and outcome
  records, separate from the trial store.
- **Reconciled analyses:** `results/e24b_reconciled.json` -- authoritative for E24-B after
  the mid-run recording corrections.
- **Exported benchmark:** `site/data/benchmark.json` -- regenerated from trial stores by
  `scripts/export_benchmark.py`.

## E24-B reconciliation

E24-B ran in two processes, and the suite builder was edited between them. Two corrections
were applied and are documented in `reports/E24B_PRIMITIVES.md`:

1. **Legend exposure.** 8 OFFU V2 trials across 7 distinct cases (only dict-01 ran on both
   models) were transmitted without the legend. The remaining 408 carried the full payload+legend prompt. Every trial's
   transmitted prompt is reconstructed deterministically from the stored payload, legend and
   question, and matched against the attempt log's `sha256(prompt)`. All 416 reconstruct to
   an actual attempt.

2. **Recorded `payload_tokens`.** The runner was changed mid-run from recording
   payload+legend to recording the full assembled prompt. 106 trials recorded a value 59--64
   tokens below their true prompt size; 310 recorded the full prompt. No observation was
   modified: the raw store is untouched, and `results/e24b_reconciled.json` holds the
   authoritative `prompt_tokens_recon` used by every table in the report.

Question and answer drift is 0 across all 416 trials, so accuracy comparisons are valid.

## Cache-hit caveats

In E24-Selection, 32 of 128 trials were served from byte-identical responses in the
persistent response cache (the selector chose the same representation as the `csv` or
`offu_v2` arm on those cases). Their usage is nominal, and the expenditure table in the
report shows only the 96 billed HTTP attempts. Algorithm comparisons use the nominal
deployment cost (one request per table at the selected representation).

## Regenerating the benchmark

```bash
.venv/bin/python scripts/export_benchmark.py
```

This reads all trial stores, computes per-model-per-condition summaries, and writes
`site/data/benchmark.json`. The script also writes `site/data/families.json` (case counts by
family from E23).

## Running tests

```bash
.venv/bin/python -m pytest -q
```

The test suite covers:

- Codec round-trip (property-based, 300+ adversarial examples)
- Selector correctness
- Benchmark integrity (no answer leaks, frozen hashes)
- Accounting integrity (attempt log vs trial store)

## Reproducing live experiments

Live experiments require API credentials and explicit budget configuration. They are not run
as part of the test suite. The experiment scripts are in `scripts/` and each has a
`--dry-run` mode that validates the setup without making API calls.

**Do not run live experiments without explicit authorization.** See `CONTRIBUTING.md`.