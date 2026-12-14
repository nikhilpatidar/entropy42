# Response policy: `p1-answer-only` vs `p0-historical` on identical payloads

**Status: exploratory, in-distribution comparison.** This is not a statistical
non-inferiority claim. The sample is ceiling-saturated (see Conclusion), so accuracy
differences between policies cannot be resolved here; only the token-accounting effect is
measured cleanly.

## Design

- **Cases:** 24 in-distribution E25 comprehension cases (`datasets/comprehension_cases.json`;
  families `seq`/`delta`/`dict` over `event_log`, `synthetic_linear_walk`, `agent_state`,
  `users_defaults`), reusing the E24-B generators, so not an independent distribution.
- **Representations (6):** minified `json`, typed `csv` (grammar v2), `offu_v2` (grammar v2),
  `toon`, `row_template`, `group_defaults`. Every stored payload was strict-round-trip
  verified by the builder before any call.
- **Models (2):** `deepseek-v4.1-flash-1017` and `qwen3.8-flash`.
- **Policies:** `p1-answer-only` (rp-v1 protocol template) and `p0-historical` (historical
  prompt templates from `entropy42.prompt`, unchanged). Both policies were run against the
  **same stored payloads**: both run manifests record the identical case hash
  `4fc7f6419b0f` and protocol version `rp-v1`.
- **Stores:** `results/live/rp-v1.trials.jsonl` (288 trials, p1) and
  `results/live/rp-v1-p0.trials.jsonl` (288 trials, p0) — 24 cases x 6 representations x
  2 models per policy. `max_tokens = 8192`; shuffle seeds 3141 (p1) and 3142 (p0).
  Both stores: 0 truncations, 0 errors, 0 missing usage reports.
- **Cost model** (from `scripts/analyse_response_policy.py`): input price 1, cached input
  0.1, output price r; per-trial cached input deducted before cold input is priced;
  cost per correct = total cost / end-to-end successes.

## Results — `p1-answer-only` (rp-v1 store)

| model | repr | n | e2e | mean in | mean out | mean cached | mean lat (ms) | $/corr r=1 | r=2 | r=5 | r=10 | r=20 | r=50 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek | json | 24 | 1.000 | 6967.2 | 74.2 | 1216 | 4127.8 | 0.005947 | 0.006021 | 0.006244 | 0.006614 | 0.007356 | 0.009581 |
| deepseek | csv | 24 | 1.000 | 4703.5 | 72.0 | 1104 | 3443.8 | 0.003782 | 0.003854 | 0.004070 | 0.004429 | 0.005149 | 0.007308 |
| deepseek | offu_v2 | 24 | 1.000 | 4598.0 | 338.8 | 901.3 | 11681.3 | 0.004126 | 0.004464 | 0.005481 | 0.007175 | 0.010563 | 0.020726 |
| deepseek | toon | 24 | 1.000 | 5005.6 | 77.5 | 1136 | 3750.4 | 0.004061 | 0.004138 | 0.004370 | 0.004758 | 0.005532 | 0.007856 |
| deepseek | row_template | 24 | 1.000 | 3868.8 | 147.0 | 944 | 4042.4 | 0.003166 | 0.003313 | 0.003754 | 0.004490 | 0.005960 | 0.010371 |
| deepseek | group_defaults | 24 | 1.000 | 4534.5 | 124.3 | 933.3 | 4280.7 | 0.003819 | 0.003943 | 0.004316 | 0.004937 | 0.006180 | 0.009909 |
| qwen | json | 24 | 1.000 | 7162.5 | 92.0 | 1258.7 | 4732.3 | 0.006122 | 0.006214 | 0.006490 | 0.006949 | 0.007869 | 0.010628 |
| qwen | csv | 24 | 1.000 | 5007.3 | 80.4 | 1493.3 | 3745.6 | 0.003744 | 0.003824 | 0.004065 | 0.004467 | 0.005271 | 0.007682 |
| qwen | offu_v2 | 24 | 1.000 | 5010.4 | 413.8 | 1290.7 | 7181.8 | 0.004263 | 0.004676 | 0.005918 | 0.007987 | 0.012125 | 0.024538 |
| qwen | toon | 24 | 1.000 | 5381.2 | 64.7 | 1536 | 3418.7 | 0.004063 | 0.004128 | 0.004322 | 0.004645 | 0.005292 | 0.007232 |
| qwen | row_template | 24 | 0.958 | 4064.1 | 127.9 | 1125.3 | 4089.3 | 0.003317 | 0.003451 | 0.003851 | 0.004518 | 0.005853 | 0.009856 |
| qwen | group_defaults | 24 | 1.000 | 4766 | 121.7 | 1152 | 3936.4 | 0.003851 | 0.003973 | 0.004338 | 0.004946 | 0.006163 | 0.009815 |

## Results — `p0-historical` (rp-v1-p0 store)

| model | repr | n | e2e | mean in | mean out | mean cached | mean lat (ms) | $/corr r=1 | r=2 | r=5 | r=10 | r=20 | r=50 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| deepseek | json | 24 | 1.000 | 7000.4 | 131.2 | 1466.7 | 4069.8 | 0.005812 | 0.005943 | 0.006337 | 0.006993 | 0.008305 | 0.012243 |
| deepseek | csv | 24 | 1.000 | 4664.3 | 137.8 | 1296 | 4790.4 | 0.003636 | 0.003774 | 0.004187 | 0.004876 | 0.006255 | 0.010390 |
| deepseek | offu_v2 | 24 | 1.000 | 4920.5 | 263.6 | 1344 | 6561.5 | 0.003975 | 0.004238 | 0.005029 | 0.006347 | 0.008983 | 0.016892 |
| deepseek | toon | 24 | 1.000 | 5074.9 | 124.5 | 1146.7 | 3768.5 | 0.004167 | 0.004292 | 0.004666 | 0.005288 | 0.006534 | 0.010270 |
| deepseek | row_template | 24 | 1.000 | 3793.5 | 202.6 | 949.3 | 5687.7 | 0.003142 | 0.003344 | 0.003952 | 0.004965 | 0.006992 | 0.013070 |
| deepseek | group_defaults | 24 | 0.958 | 4603.8 | 205.2 | 1120 | 5614.3 | 0.003966 | 0.004180 | 0.004823 | 0.005893 | 0.008035 | 0.014459 |
| qwen | json | 24 | 1.000 | 7377.1 | 124.8 | 1802.7 | 4671.4 | 0.005879 | 0.006004 | 0.006379 | 0.007003 | 0.008251 | 0.011994 |
| qwen | csv | 24 | 1.000 | 5076.6 | 124.4 | 1642.7 | 4919.3 | 0.003723 | 0.003847 | 0.004220 | 0.004842 | 0.006087 | 0.009819 |
| qwen | offu_v2 | 24 | 1.000 | 5188.2 | 510.6 | 1552 | 8209.7 | 0.004302 | 0.004813 | 0.006345 | 0.008898 | 0.014004 | 0.029323 |
| qwen | toon | 24 | 1.000 | 5342.0 | 137.6 | 1941.3 | 4494.1 | 0.003732 | 0.003870 | 0.004283 | 0.004971 | 0.006347 | 0.010476 |
| qwen | row_template | 24 | 1.000 | 4169.6 | 210.0 | 1317.3 | 6175.6 | 0.003194 | 0.003404 | 0.004034 | 0.005084 | 0.007185 | 0.013486 |
| qwen | group_defaults | 24 | 1.000 | 4943.8 | 338.8 | 1536 | 6165.7 | 0.003900 | 0.004239 | 0.005256 | 0.006950 | 0.010338 | 0.020503 |

All cell summaries and deltas above come from `results/rp-policy-interaction.json`
(per model x representation, 24 paired cases each).

## Paired interaction: p0 minus p1 (case-clustered bootstrap, 2000 resamples)

| model | repr | Δ output tokens | 95% CI | Δ $/correct r=5 | 95% CI | Δ e2e |
|---|---|---|---|---|---|---|
| deepseek | json | +57.1 | [41.5, 77.0] | +0.000093 | [-0.0003, 0.0004] | 0 |
| deepseek | csv | +65.9 | [48.8, 84.7] | +0.000117 | [-0.0001, 0.0003] | 0 |
| deepseek | offu_v2 | -75.2 | [-361.5, 126.6] | -0.000452 | [-0.0018, 0.0006] | 0 |
| deepseek | toon | +47.1 | [34.3, 60.6] | +0.000295 | [0.0001, 0.0006] | 0 |
| deepseek | row_template | +55.6 | [8.9, 108.4] | +0.000198 | [-0.0001, 0.0005] | 0 |
| deepseek | group_defaults | +80.9 | [4.6, 187.3] | +0.000306 | [-0.0000, 0.0008] | -0.042 |
| qwen | json | +32.8 | [15.1, 51.4] | -0.000111 | [-0.0006, 0.0004] | 0 |
| qwen | csv | +44.0 | [29.5, 56.7] | +0.000155 | [0.0000, 0.0003] | 0 |
| qwen | offu_v2 | +96.8 | [-292.4, 496.9] | +0.000427 | [-0.0015, 0.0024] | 0 |
| qwen | toon | +73.0 | [57.5, 90.4] | -0.000039 | [-0.0005, 0.0003] | 0 |
| qwen | row_template | +82.2 | [41.5, 136.8] | +0.000344 | [0.0001, 0.0006] | +0.042 |
| qwen | group_defaults | +217.1 | [32.7, 487.4] | +0.000918 | [-0.0001, 0.0023] | 0 |

Store-level accounting: p1 billed 41,618 output tokens across 288 trials; p0 billed 60,274 —
p1 is about 31% lower on billed output in total (inputs: 1,465,659 vs 1,491,716; cached
338,176 vs 410,752).

## Conclusion

- **What the answer-only policy buys:** a large, consistent reduction in *billed* output
  tokens. The p0-minus-p1 output delta is positive in 10 of 12 model x representation cells,
  with a CI excluding zero in 8 of them (the two exceptions are `offu_v2` on both models,
  where per-case variance is huge: CIs [-361.5, 126.6] and [-292.4, 496.9]). The historical
  policy also runs slower on average (e.g. deepseek csv 4790 ms vs 3444 ms).
- **What it does not change:** accuracy. On this ceiling-saturated in-distribution sample,
  22 of 24 model x representation cells are 24/24 under both policies; the two exceptions
  (deepseek `group_defaults` under p0 at 23/24, qwen `row_template` under p1 at 23/24) are
  single-case differences in opposite directions, consistent with ceiling noise rather than a
  policy effect. At r = 5 the cost per correct differs by at most ~0.0009, and only two CIs
  (deepseek toon, qwen row_template) exclude zero.
- **Honest framing:** this is an exploratory, in-distribution comparison on a sample where
  both policies sit at or near the accuracy ceiling. It demonstrates that the answer-only
  policy cuts billed output tokens; it does **not** establish accuracy non-inferiority — a
  perfect score on every case is a ceiling, not evidence of equal accuracy on harder or
  larger tables.