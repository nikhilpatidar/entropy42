# Next Steps (prioritised)

Ordered by information gained per unit of risk. "Blocked" means external to this session.

## 0. BLOCKED — live E3 (operator action required, not engineering)
The endpoint's credential expired on 2026-11-28; the relay serves an access notice as HTTP 200
content. Nothing can be learned about comprehension until it is renewed. No bypass, alternate
credential or purchase was attempted. When renewed, run:
```
.venv/bin/python scripts/run_comprehension.py --budget configs/eval_budget.json --rows 60 --bank-rows 30
```
144 trials, ≈$4.6 projected at conservative Opus pricing; the script refuses to start if the
projection exceeds the authorised cap or if the budget file is not confirmed.

## 0b. DONE this session — E7/E9/E10/E11
Real-data replication (E7), OFFU V2 ablation (E9), automatic portfolio selection (E10), and
text-domain transfer tests (E11) are implemented, measured and recorded.

## 1. Per-column coding inside one payload (highest-value offline work)
E11 shows the ceiling: `AutoCodec` picks one codec per table, so a delta-friendly timestamp
column and a dictionary-friendly level column cannot both be exploited (0.634 achieved on a
repetitive log; a per-column bound should be lower). Design: a column-mode header `col:mode`
with modes {literal, dict, delta, run}, each priced with the counter; select greedily per
column with full-payload re-pricing, as OFFU V2 does for defaults. Success criterion: beat both
V1 and V2 on every E9 dataset *and* improve the E11 log cases.

## 2. Near-repetition codec for logs (templates with slots)
Line dedup failed because lines differ only in timestamps/ids. Cluster lines into templates,
emit template plus per-line slot values. Measure against `columnar` on both log variants;
expect the varied log to improve most.

## 3. Nested-JSON factoring
`nested_api` currently has only `minjson` (4,471 tokens). A lossless shape-plus-repeated-object
codec (factor repeated key sets, columnarise homogeneous arrays) is the natural next codec and
tests H5 on nested rather than tabular data.

## 4. E9 replication on a second real dataset
One real table is not evidence. Add a licensed dataset with a different structure (no
contiguous id, long strings, missing values) and repeat E7/E9. Watch whether V2's advantage
vanishes when no column has a dominant default.

## 5. Comprehension pilot as soon as credentials work
Start with the two cheapest conditions (CSV vs OFFU V2 on `users_defaults`, ~10 questions) for
a fast signal on H7 before committing the full matrix. If OFFU accuracy is far below CSV, the
rule branch is dead and the project pivots to the format/tokenization characterisation.

## 6. Theory: per-column coding bound
Formalise the E11 observation: for independent-ish columns with different stationary
distributions, table-wide single-codec selection is dominated by per-column selection; the loss
is bounded by the sum of per-column divergences between the chosen and optimal codes.

## 7. Original plan items still open
E7 done; the following remain from the earlier list: break-even analysis (RQ7), tracked summary
CSV export, cross-seed variance, non-OpenAI tokenizers (G6, blocked on files), legend ablation
(E4, needs live calls), paper draft.

## 8. Housekeeping
README config reference fixed. `results/` vs `results/raw/` ignore rule still undecided. Do not
commit without an explicit request.

---

## What would falsify the project's thesis fastest
Run E3 on the two cheapest conditions (CSV vs OFFU, `users_defaults` only, ~10 questions,
small model, ~5 requests). That is the highest-information single experiment available and
needs the least budget — once the endpoint works again.


## Phase VIII (2026-12-10) — live programme
1. E20 live: pilot (dev split, 8 cases × 7 reps × 2 models) under `scripts/run_e20.py`, prepaid mode. Then held-out `datasets/e20_test.json` (120 cases).
2. Legends now complete for TOON/ONTO/OFFU V2/CIC and injected into every prompt; legend tokens are counted. CIC dictionary words are emitted literally (`plain_dicts=True`) for readability.
3. E21 scaling: sizes 30–10,000 × exception densities 0–50%, favourable and unfavourable cases.
4. Open: git has no commits (housekeeping); the relay's underlying model identities are unverified.
