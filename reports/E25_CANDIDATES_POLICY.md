# E25 — Candidates and response policy on fresh cases

**Status: complete.** 288/288 scheduled trials = 24 cases x 6 representations x 1 policy x 2
models. This run was prepared for the 0.2 release candidate; it does not modify any historical
experiment.

- Artifact: `results/live/rp-v1.trials.jsonl` (288 trials), attempt log
  `results/live/attempts/rp-v1.attempts.jsonl`, analysis `results/rp-v1-analysis.json`
  (`scripts/analyse_comprehension.py`).
- Case set: `datasets/comprehension_cases.json`, hash `datasets/comprehension_protocol_hash.txt`
  = `ed8a62fedd2c`. Fresh seeds (130 000+), reusing the E24-B table families and question mix.
  Like the E24 selector suite this *uses* E24-B's generators, so it is not an independent
  distribution.
- Representations: minified JSON, typed CSV (grammar v2), OFFU V2 (grammar v2), TOON
  (`toon-format` 1.2.0, lazily imported), `row_template` and `group_defaults` from
  `entropy42.codecs.candidates`. Every stored payload was strict-round-trip verified by the
  builder before any call.
- Policy: `p1-answer-only` from the rp-v1 protocol (`research/PROTOCOL_RESPONSE_POLICY.md`).
  `max_tokens = 8192`, temperature 0, shuffled with seed 3141.

## Results (answer-only, 24 cases per cell)

| model | representation | e2e | mean input | mean output | $/correct r=5 | trained on this distribution |
|---|---|---|---|---|---|---|
| deepseek | **row_template** | 24/24 | 3,869 | 147 | **0.00375** | yes |
| deepseek | typed CSV | 24/24 | 4,704 | 72 | 0.00407 | no |
| deepseek | group_defaults | 24/24 | 4,535 | 124 | 0.00432 | yes |
| deepseek | TOON | 24/24 | 5,006 | 78 | 0.00437 | no |
| deepseek | OFFU V2 | 24/24 | 4,598 | 339 | 0.00548 | no |
| deepseek | minified JSON | 24/24 | 6,967 | 74 | 0.00624 | no |
| qwen3.8-flash | **row_template** | 23/24 | 4,064 | 128 | 0.00385 | yes |
| qwen3.8-flash | typed CSV | 24/24 | 5,007 | 80 | 0.00407 | no |
| qwen3.8-flash | TOON | 24/24 | 5,381 | 65 | 0.00432 | no |
| qwen3.8-flash | group_defaults | 24/24 | 4,766 | 122 | 0.00434 | yes |
| qwen3.8-flash | OFFU V2 | 24/24 | 5,010 | 414 | 0.00592 | no |
| qwen3.8-flash | minified JSON | 24/24 | 7,163 | 92 | 0.00649 | no |

Paired against typed CSV at equal policy (case-clustered bootstrap, 2,000 resamples, seed 5150):

| contrast | Δ e2e | 95% CI | Δ$/correct r=5 | 95% CI |
|---|---|---|---|---|
| row_template − CSV (deepseek) | +0.000 | [0, 0] | **−0.00032** | [−0.0007, 0.0000] |
| row_template − CSV (qwen) | **−0.042** | [−0.125, 0] | −0.00037 | [−0.0007, −0.0000] |
| group_defaults − CSV (deepseek) | +0.000 | [0, 0] | +0.00025 | [+0.0001, +0.0004] |
| group_defaults − CSV (qwen) | +0.000 | [0, 0] | +0.00027 | [+0.0001, +0.0005] |
| TOON − CSV | +0.000 | [0, 0] | +0.00026…0.00030 | positive both models |
| OFFU V2 − CSV | +0.000 | [0, 0] | +0.00141 / +0.00185 | positive both models |
| CSV − OFFU V2 | +0.000 | [0, 0] | −0.00141 / −0.00185 | negative both models |

At r = 1 row templates are cheapest on both models too (0.00317 / 0.00332 against typed CSV
0.00378 / 0.00374); at r = 50 the ordering reverses (see Limitations).

## Findings

1. **Row templates are the only representation cheaper than typed CSV per correct answer on both
   models** — by about 8% at r = 5, and with the same input-side character as every earlier
   result (input −18% against CSV, output +75%/+59%). On qwen3.8-flash it answered 23/24: the single
   miss was the retrieval question "target of the row with step 127", answered
   `src/module_3.py` instead of `src/module_1.py`. That is one case, so it is **not** evidence
   of an accuracy cost; it is evidence that a template carrier asks the reader to follow a code
   table, and that this should be re-tested with more cases before exposure.
2. **Both candidate arms were developed on the same synthetic distributions** as this suite
   (tables built by the E24-B builders, seeds ≤ 130 200). Their token advantage is therefore a
   *trained-on-this-distribution* measurement, not a held-out generalisation. The suite is
   fresh-seeded, but it is not an independent distribution.
3. **On this answer-only policy, OFFU V2 is not cheaper than typed CSV** (it costs +0.0014 to
   +0.0019 per correct answer, driven by +339/+414 output tokens). The E24-B finding that OFFU
   V2 beats CSV per correct answer was measured under the *historical brief-reasoning* prompt;
   this run does not reproduce it. To compare policies at equal representation a second run with
   `p0-historical` is still to be executed; it is planned, not done.
4. **TOON sits between typed CSV and OFFU V2** on input tokens and is more expensive than both
   in cost per correct answer on this suite.
5. **Ceiling warning.** Five of six representations are 24/24 on deepseek and four of six on
   qwen3.8-flash; these are not powered accuracy comparisons, and the cost ordering above is what
   the run supports.

## Response-policy comparison (p0-historical, 288 trials)

The historical brief-reasoning policy was then run on the same 24 cases and six
representations (`results/live/rp-v1-p0.trials.jsonl`); the answer-only trials were not
repeated. Full interaction table: `results/rp-policy-interaction.json`.

| model | representation | $/correct p1 | $/correct p0 | Δ output tokens (p0−p1) | Δ e2e |
|---|---|---|---|---|---|
| deepseek | row_template | 0.00375 | 0.00395 | +56 | 0 |
| deepseek | typed CSV | 0.00407 | 0.00419 | +66 | 0 |
| deepseek | group_defaults | 0.00432 | 0.00482 | +81 | −1 case |
| deepseek | TOON | 0.00437 | 0.00467 | +47 | 0 |
| deepseek | OFFU V2 | 0.00548 | **0.00503** | **−75** | 0 |
| deepseek | JSON | 0.00624 | 0.00634 | +57 | 0 |
| qwen3.8-flash | row_template | 0.00385 | 0.00403 | +82 | +1 case |
| qwen3.8-flash | typed CSV | 0.00407 | 0.00422 | +44 | 0 |
| qwen3.8-flash | group_defaults | 0.00434 | 0.00526 | +217 | 0 |
| qwen3.8-flash | TOON | 0.00432 | 0.00428 | +73 | 0 |
| qwen3.8-flash | OFFU V2 | 0.00592 | 0.00635 | +97 | 0 |
| qwen3.8-flash | JSON | 0.00649 | 0.00638 | +33 | 0 |

**Interaction findings.**
- The cost ranking is almost policy-invariant: row templates stay cheapest on costing per
  correct answer on both models under both policies (deepseek: row_template 0.00375/0.00395;
  qwen3.8-flash: 0.00385/0.00403). The only order change is `group_defaults` vs TOON on
  deepseek under p0.
- Asking for reasoning costs about 33–82 more output tokens per trial for most
  representations, and more for group_defaults on qwen3.8-flash (+217).
- **OFFU V2 is the exception**: on deepseek, reasoning *cuts* its output by 75 tokens and
  makes it cheaper than its answer-only arm (0.00503 vs 0.00548), but it still does not
  overtake typed CSV under either policy. The effect does not replicate on qwen3.8-flash.
- Accuracy differences across policies are within one case and in both directions; they are
  ceiling noise, not evidence of an interaction.
- The reasoning policy costs slightly more per correct answer at r = 5 for almost every
  representation, so answer-only remains the better default on this suite.

## Limitations

- 24 cases per cell; synthetic tables; one policy (answer-only); two relay endpoints whose served
  identity is unverified.
- The two candidate encoders are tuned on this distribution (finding 2).
- Output-token differences of this size (72 vs 147) decide the high-ratio ranking: at r = 50 the
  order changes. Deepseek: typed CSV 0.00731 and TOON 0.00786 are cheapest, row_template
  0.01037, JSON 0.00958, group_defaults 0.00991, OFFU V2 0.02073. Qwen3.8-flash: TOON 0.00723,
  typed CSV 0.00768 cheapest, row_template 0.00986, group_defaults 0.00982, JSON 0.01063,
  OFFU V2 0.02454. The row-template advantage is therefore an input-price advantage that
  reverses once output tokens dominate.

## Design note: the linear-walk quarter was replaced before any run

The suite planned in `research/PROTOCOL_RESPONSE_POLICY.md` originally gave half its cases to
the synthetic linear walk — the shape where typed CSV wins. That mix would have measured the
candidates almost entirely on the one shape they cannot exploit. It was replaced with the
E24-B 8/8/8 mix before any trial was collected, so `datasets/comprehension_cases.json` is 8
linear-walk (delta), 8 sequential and 8 default-heavy cases, and the report files that mix
as the one every number above was measured on. **No pilot run on the earlier mix exists**, and
none is claimed.
