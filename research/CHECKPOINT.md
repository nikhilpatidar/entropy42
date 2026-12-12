# Entropy42 checkpoint

- Phase IV pilot: json 15/18 vs offu_v2 13/18 (deepseek). Significant? no. Equivalent? unknown.
- Do NOT claim equivalence from p-values.
- Pending: E12 docs, token-budget calibration, provider overhead calibration, OFFU V3, compositional codec.

## Phase V status (2026-12-10)
- E12/E13/E14/E15 recorded; D13 recorded.
- OFFU V3 (explicit row ids) implemented, lossless, +12 tokens on the test set, no measured gain.
- NOT DONE: compositional per-column codec; reasoning-complexity feature extractor; reasoning-aware selector; Experiments B-F. Do not claim otherwise.
- Next highest-value experiment: Experiment B (delta anchors) and a powered counting task, since counting recall dominates errors.
- E16: anchors do not help (7/9 vs 5/10 vs 6/10); inconclusive at n~10 but no support. Phase V spend ~190 weighted, ~62 attempts.

## Phase VI status (2026-12-10)
- CIC implemented (src/entropy42/codecs/cic.py): per-column modes raw/const/dict/rle/deflt/delta/dadelta/seq, greedy + 1-opt local search priced on whole payload, explicit value marker for empty strings, percent-encoded values, strict decode (count checks, bounded allocation).
- Full suite: 90 tests pass, including CIC in the 300-example adversarial property test.
- Offline benchmark (cl100k payload tokens): see report; CIC beats conv baseline on every dataset (120 vs 2249 users; 35883 vs 43103 bank).
- NOT RUN: live comprehension (A/B/C, 240 trials). Command prepared; quota unverified for today; would need the v4 runner with cic conditions.
- NOT IMPLEMENTED: TOON/JTON reproduction (no verified implementation obtained); reasoning-complexity extractor; reasoning-aware selector.

## Phase VII status (2026-12-10, closed)
- 92 tests pass. CIC `delta` bug fixed (was anchored every row). `#` separator fix verified.
- Competitors installed in `.venv-bench`: toon-format 1.2.0, jton 1.0.3, onto 0.1.0 @ ea168805. 21/21 round-trips.
- E17: 200 cells, 0 failures; CIC mean payload 0.322 vs OFFU V2 0.457, typed CSV 0.579, ONTO 0.609, TOON 0.668, JTON 0.785; beats best external 20/20. local search = no effect.
- E18/E19 recorded (E18 was mock-only and correlated; superseded by E20). Artefacts under results/.

## Phase VIII status (2026-12-10, in progress)
- Prepaid research mode implemented (`configs/prepaid_research.json`): no manual quota, no reserve, cumulative ledger, clean stop on provider exhaustion (HTTP 402 / exhausted 429), resumable checkpoints.
- E20 protocol frozen (`research/PROTOCOL_E20.md`, hash in `datasets/e20_protocol_hash.txt`): one independent table per case, dev (8) / held-out (120), 10 categories, 7 reps, complete legends for every format.
- Offline verification: 840/840 cells round-trip exactly, no answer leaks (`scripts/verify_e20.py`).
- LIVE PILOT: running (`exp_id=e20-pilot-v1`), manifest in `results/live/e20-pilot-v1.trials.jsonl`.

## Phase VIII status (2026-12-10/11, experiments complete)
- **E20 complete**: 1,680 trials (120 independent held-out cases × 7 reps × 2 models). Ledger 1,668 attempts, 4,176 weighted, 10.95M input / 810k output. Reports: `reports/E20_COMPREHENSION.md`.
- **Result**: CIC compresses best (E17) and is cheapest per completion (E21), but is significantly *less accurate* than JSON/CSV at equal information (paired −0.13/−0.10, CIs exclude 0). Failure modes concentrate in delta reconstruction (37/64 = 0.58, incl. 45% on tables other formats answer) and RLE counting (0.55). `deflt` is robust (3%). ONTO fails default/intersection entirely.
- **Compression overhead**: on matched successes CIC saves 347 input tokens but spends +276 output tokens vs OFFU V2; net indistinguishable from zero.
- **E21 complete** (53 buildable specs, 265 trials): CIC tokens/success nearly flat with n; prompt 3.2k vs 50.2k (JSON) at n=3,000; accuracy parity or better on the default-exception counting family, incl. at 1–10% density.
- **Not runnable**: 0% density specs (frozen generator needs ≥1 exception) and n=10,000 (prompt guard).
- **Decision**: A supported; B partial (cheaper per completion, lower accuracy, not cheaper than OFFU at equal accuracy); C/D/E not supported. Reasoning-aware selector proposed for next phase, not implemented.
- Remaining housekeeping: git still has no commits; relay model identities unverified; failed-trial usage missing (lower bounds).

## Phase IX status (2026-12-11)
- Phase VIII accounting corrected (see reports/E20_COMPREHENSION.md "Correction"); harness bug fixed (QuotaExhausted no longer written as a trial); E20 re-completed 1,680/1,680.
- Prior art verified: XRON (larger than CIC on all our tables; bank L3 round-trip fails), ctxfold (larger than CIC; documents output overhead), HEDL (larger; exact round-trip fails: integer ids rejected by its own parser; arrays wrapped in {"items"}), tokenfold (PASSTHROUGH/0% on our tables), AFS-TU unverified (paywall).
- Cost: OFFU V2 dominates CIC at every tested input/output price ratio; CIC never on the Pareto frontier. Cold r=5 cost/success: offu 7,357 vs cic 11,010. Warm-cache (hypothetical, 0.1x input) r=5: jton 2,409 < toon 2,419 < json 3,324.
- Local response cache hits in E20: 15/1,680 inferred; this is NOT a provider prompt-cache rate.
- Reliability predictor: representation features add ~0.007 log-loss over difficulty-only → simple rules preferred.
- E22 complete (288 trials): deflt +0.833 [+0.708,+0.958]; rle +0.375 [+0.167,+0.625]; delta −0.417 [−0.667,−0.167]; dict/seq/positional CIs include 0. Report: reports/E22_INTERVENTIONS.md.
- Next: E23 deflt replication vs JSON/CSV/OFFU V2 on fresh seeds; semantic OFFU candidate; independent selector evaluation.

## Phase IX status (2026-12-12, E23 complete)
- **E23 complete**: 672/672 trials = 48 fresh-seed cases x 7 reps x 2 models (`results/live/e23-v1.trials.jsonl`; `reports/E23_REPLICATION.md`; analysis `scripts/analyse_e23.py`). Ledger over surviving records: 672 attempts, 643 successes, 29 failures, 1,680 weighted, 2.92M input / 752k output tokens.
- **Result 1**: on default-heavy tables CIC is at parity with JSON (cic-json +0.021 [-0.062,+0.104] deepseek; -0.062 [-0.146,+0.000] qwen) and 5-6k tokens cheaper per matched success (−6,294 [−7,664,−5,030]; −5,205 [−6,585,−3,877]). E20's CIC penalty is therefore primitive-specific (delta/RLE), not general.
- **Result 2 (new mechanism)**: `cic_explicit` (all columns `raw`) collapses to E2E 0.33/0.31 despite *smaller* prompts than JSON, with 13/32 output-cap truncations, because raw lists carry no row boundaries and no cross-column alignment. CIC's implicit modes buy alignment, not compression as such.
- **Result 3 (negative)**: semantic OFFU candidate is at parity on accuracy and **more expensive** per matched success (+235 [+11,+490]; +517 [+9,+1,119]). Not adopted.
- **Caveat**: qwen saturates (json/csv/toon = 1.000), so qwen magnitudes are unidentified; E23's design is too easy for qwen at these sizes.
- **Integrity (all archived)**: 119 duplicate records from two concurrent runners (pre-dedupe archive; `run_e23.py` now takes an exclusive lock); 370 records written by a `weighted=None` ledger bug quarantined (`e23-v1.trials.qwen-ledger-bug.jsonl`, `...deepseek-ledger-bug.jsonl`). Weighted counts surviving trials only; provider also billed the 119 duplicated calls, so true billed usage is higher.
- **E21 report corrected**: table now matches its artefact (CIC 7/7 at n=300, 6/7 at n=1,000).
- Remaining: E24 selector evaluation (scaffolded, not run); git still has no commits.
