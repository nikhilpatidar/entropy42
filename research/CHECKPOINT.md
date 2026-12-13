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
- **Result 1**: on default-heavy tables CIC is much cheaper and **accuracy non-inferiority is not established**. cic-json accuracy +0.021 [-0.062,+0.104] deepseek, -0.062 [-0.146,+0.000] qwen — neither supports a 1-3 pp margin. Token saving is unambiguous: -6,294 [-7,664,-5,030] and -5,205 [-6,585,-3,877] per matched success. E20's CIC penalty is primitive-specific (delta/RLE), not general, but it is not zero on default-heavy tables.
- **Family split**: default-heavy `users_defaults` (30) CIC 30/30 deepseek vs JSON 28/30 (one JSON rate-limit error); negative controls (12, no default column) qwen CIC 9/12 vs JSON 12/12 (-0.250 [-0.500,+0.000]), semantic 8/12 (-0.333 [-0.583,-0.083]). Pooled tables hid this.
- **Result 2 (new mechanism)**: `cic_explicit` (all columns `raw`) collapses to E2E 0.33/0.31 despite *smaller* prompts than JSON, with 13/32 output-cap truncations, because raw lists carry no row boundaries and no cross-column alignment. CIC's implicit modes buy alignment, not compression as such.
- **Result 3 (negative)**: semantic OFFU candidate shows no significant accuracy difference but is **more expensive** per matched success (+235 [+11,+490]; +517 [+9,+1,119]). Not adopted.
- **Caveat**: qwen saturates on the default-heavy and event_log families (json/csv/toon/cic/offu all 1.000), so qwen magnitudes there are unidentified; it does *not* saturate on the negative controls.
- **Integrity (all archived)**: 119 duplicate records from two concurrent runners (pre-dedupe archive; `run_e23.py` now takes an exclusive lock); 370 records written by a `weighted=None` ledger bug quarantined (`e23-v1.trials.qwen-ledger-bug.jsonl`, `...deepseek-ledger-bug.jsonl`). Weighted counts surviving trials only; provider also billed the 119 duplicated calls, so true billed usage is a floor.
- **Harness hardened (Phase IX §1)**: immutable attempt log (`results/live/attempts/`) separate from the deduplicated observation store; usage type validation before execution; pre-request failures re-raised, never recorded as trials; `SingleWriterLock`; `scripts/reconstruct_ledger.py` repaired the E23 null history entry as a flagged lower bound (604); 25 new integrity tests, 117 total pass; first local git commit 8f2794b (not pushed).
- **E21 report corrected**: table now matches its artefact (CIC 7/7 at n=300, 6/7 at n=1,000).
- Remaining: E24 selector evaluation (scaffolded, not run); git still has no commits.

## Phase IX status (2026-12-13, E24-A complete, E20 reconciled)
- **Parser/round-trip fixed**: `scripts/align_arms.py` block-arm column initialisation and grouped-exception splitting (paren-aware). 36 alignment tests, 158 total pass. `python scripts/align_arms.py` self-test passes all six arms on the adversarial doc and four synthetic families.
- **E24-A complete**: 192/192 trials = 16 fresh-seed cases (>=96,000) x 6 layout arms x 2 models (`results/live/e24a-v1.trials.jsonl`; attempt log `results/live/attempts/e24a-v1.attempts.jsonl`; `reports/E24A_ALIGNMENT.md`). 480 weighted, 632k input / 108k output, no retries, no duplicates, 1 schema error (indexed, billed, counted as failure).
- **E24-A result**: row-preserving layouts (A full rows, D 4-row blocks, E defaults+exceptions, F grouped structural) are 16/16 on both models; row-dropping layouts (B bare column lists, C anchors every 8) fail at 14/16 and 13/16, paired −0.125 / −0.188 vs A (case-clustered CI upper bound 0.000). Failures are exactly the accumulation-across-rows questions. C (anchors) is *worse* than B on truncations/errors and cost. Cost per correct: A/D/E/F ≈ 0.0046–0.0052; B 0.0084–0.0088; C 0.0113–0.0126. Caveat: 4/6 arms tie at ceiling — not a parity-at-scale result.
- **E20 reconciled against raw store** (`reports/E20_RECONCILIATION.md`): store has 1,680 unique trials, no duplicates. Every Qwen cell taken from the stale `e20-complete-summary.json` was wrong: qwen json 0.817 (not 0.775), csv/toon 0.783, jton 0.767, cic 0.650 (not 0.633), paired cic−json −0.167 (not −0.142). DeepSeek cells were correct. `E20_COMPREHENSION.md`, `RESEARCH_DECISION.md`, `E23_REPLICATION.md` and `research/EXPERIMENTS.md` corrected; token table and per-category table recomputed from the raw store.
- **E23 cost tables** (`reports/E23_COST_TABLES.md`, `results/e23-cost-table.json`, `scripts/cost_table_e23.py`): cost per correct at input=1/output=5 → csv 0.0086, semantic 0.0091, toon/offu 0.0093, cic 0.0104, json 0.0122, cic_explicit 0.0568. CIC beats JSON but not CSV/TOON. Warm (all-input-at-0.1x) keeps CSV first. Failed attempts charged in full; 119 duplicated calls billed but absent → lower bounds.
- **Cached-token accounting added**: live client now extracts provider `prompt_tokens_details.cached_tokens` / `cache_read_input_tokens`; ledger tracks `cached_input_tokens` separately (validated ≤ input, reconstructed from attempt log); `Trial.cached_input_tokens` recorded. Relay reported zero cache tokens in every experiment so far, so all costs to date are fully cold. 158 tests pass.
- **Not done**: E24-B (primitive variants), selector evaluation, relay model-identity check. No push.

## Phase IX status (2026-12-13, E24-B + selector complete)
- **E24-B complete**: 416/416 trials = 24 fresh-seed cases (>=98,000) x (4 baselines + baseline primitive + family variants + hybrid) x 2 models (`results/live/e24b-v1.trials.jsonl`; attempt log `results/live/attempts/e24b-v1.attempts.jsonl`; `reports/E24B_PRIMITIVES.md`; analysis `results/e24b-analysis.txt`). 421 attempts, 420 outcomes, 4 retries, 25 usage-less errors (all `content is NoneType` at `finish_reason='length'`), 33 truncations (14 hybrid), 2,584,917 input / 307,634 output tokens, 410,112 reported cached input (15.9%).
- **E24-B result**: OFFU V2 and typed CSV are 24/24 on both models and are the only representations that beat JSON. **OFFU V2 is the only representation cheaper than CSV per correct answer at every ratio** (r=5: 0.0048 vs 0.0059 deepseek, 0.0045 vs 0.0055 qwen3.8-flash; 18-19%), with both input (-1,019/-994) and output (-71/-25) savings — **conditional on default-structured tables** (dict 0.72-0.78x CSV, seq 0.73-0.79x at r<=10; delta walk 1.11-1.15x/0.94-0.99x loses). Every new primitive variant costs more than CSV; **offsets 0/8**, for8 3/8, resid 6/8 (ds) / 8/8 (qw); one-column `baseline` 13/24 / 12/24; composed `hybrid` **9/24** (62% truncated/errored). Per-column evidence does not compose; row alignment carries comprehension.
- **E24-B integrity (resolved)**: `scripts/reconcile_e24b.py` reconstructs every transmitted prompt from payload+legend+question and matches the attempt log's sha256. 408 trials carried the full prompt; 8 OFFU V2 trials ran without the legend (accuracy unaffected, input slightly lower, flagged). 106 trials recorded `payload_tokens` in the earlier runner semantics (payload+legend, 59-64 tokens below the true prompt); 310 in the later (full prompt). Raw store untouched; `results/e24b_reconciled.json` is authoritative. **Question/answer drift = 0** — documents and questions are the frozen suite.
- **Selector evaluation complete**: 128/128 trials = 16 fresh-schema cases (>=99,000) x (selector, csv, offu_v2, json) x 2 models (`results/live/e24sel-v1.trials.jsonl`; `reports/E24_SELECTOR.md`; analysis `results/e24sel-analysis.txt`). 96 HTTP attempts / 32 byte-identical cache hits, 0 errors/truncations. Selector and CSV 16/16; selector cheaper per correct (r=5: -0.0007 [-0.0013,-0.0001] ds, -0.0006 [-0.0011,-0.0001] qw), **input-side only** (-1,017..-1,125 vs CSV; -3,347..-3,672 vs JSON; output +26..+38). Cheaper up to r=20 (ds) / r=10 (qw); CSV retakes at r=50. Nominal deployment vs always-CSV: -22.6%/-17.0%/+6.0% (ds r=1/5/50), -20.5%/-14.2%/+12.2% (qw).
- **Relay metadata** (`reports/RELAY_METADATA.md`): stored fields are `protocol` (openai), `finish_reason`, `usage_reported`, `cached_input_tokens`, `message_keys`, `reasoning_chars`. No served-model, system-fingerprint or provider-specific body is stored; identity remains unverified; nothing attempts to extract hidden instructions.
- **Not claimed**: statistical accuracy equivalence from the perfect 16/16 / 24/24 scores. **No push.**
