# E23 — per-format tokens and cost per correct task

Artifact: `results/live/e23-v1.trials.jsonl` (672 scheduled trials, 643 surviving records with
reported usage, 29 usage-less error records (28 length-cap + 1 HTTP 429); 37 responses in total hit the output cap). Script: `scripts/cost_table_e23.py`; machine-readable
output `results/e23-cost-table.json`.

Cost model (Phase IX brief, verbatim):

```
cost_per_correct = ((total_input - cached_input) * p_in + cached_input * p_cached
                    + output * p_out) / correct_tasks
```

Prices are relative (input = 1, output = 5, cached input = 0.1 × input per million tokens); no
vendor price is claimed. `correct_tasks` is the count of end-to-end successes (correct, not
truncated, not errored) — failures are charged in full, which is why the CIC-explicit row costs
3.9–9.5× the cheapest arm within each model. The relay does not report a prompt-cache breakdown, so
`cached_input` is **0 for every cell**; the "warm" column prices *all* input at the cache rate
as an optimistic bound, not a measured hit rate. The 119 duplicated calls (deduplicated out of
the store, preserved in `archive/`) were billed by the provider but are not in these totals:
every token figure is a **lower bound** on the true bill.

## Pooled (both models)

| rep | n | correct | e2e | input tok | output tok | in/correct | out/correct | $/correct | warm bound | mean latency ms | trunc | err |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| json | 96 | 84 | 0.875 | 795,607 | 45,167 | 9,472 | 538 | 0.0122 | 0.0036 | 13,556 | 0 | 1 |
| csv | 96 | 84 | 0.875 | 481,703 | 47,751 | 5,735 | 568 | 0.0086 | 0.0034 | 13,477 | 0 | 0 |
| toon | 96 | 87 | 0.906 | 537,084 | 54,370 | 6,173 | 625 | 0.0093 | 0.0037 | 10,237 | 0 | 0 |
| offu_v2 | 96 | 84 | 0.875 | 267,713 | 102,660 | 3,187 | 1,222 | 0.0093 | 0.0064 | 13,714 | 4 | 0 |
| cic | 96 | 82 | 0.854 | 248,472 | 120,597 | 3,030 | 1,471 | 0.0104 | 0.0077 | 19,623 | 5 | 2 |
| semantic | 96 | 81 | 0.844 | 256,679 | 95,589 | 3,169 | 1,180 | 0.0091 | 0.0062 | 16,178 | 3 | 6 |
| cic_explicit | 96 | 31 | 0.323 | 332,134 | 285,786 | 10,714 | 9,219 | 0.0568 | 0.0472 | 41,775 | 25 | 20 |

## Per model

| model | rep | correct | e2e | input tok | output tok | in/correct | out/correct | $/correct | warm | latency ms |
|---|---|---|---|---|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | json | 36 | 0.750 | 393,433 | 12,961 | 10,929 | 360 | 0.0127 | 0.0029 | 13,029 |
| deepseek-v4.1-flash-1017 | csv | 36 | 0.750 | 245,271 | 12,703 | 6,813 | 353 | 0.0086 | 0.0024 | 8,649 |
| deepseek-v4.1-flash-1017 | toon | 39 | 0.812 | 272,260 | 17,641 | 6,981 | 452 | 0.0092 | 0.0030 | 8,767 |
| deepseek-v4.1-flash-1017 | offu_v2 | 37 | 0.771 | 131,845 | 43,824 | 3,563 | 1,184 | 0.0095 | 0.0063 | 12,986 |
| deepseek-v4.1-flash-1017 | cic | 37 | 0.771 | 125,269 | 49,186 | 3,386 | 1,329 | 0.0100 | 0.0070 | 13,257 |
| deepseek-v4.1-flash-1017 | semantic | 37 | 0.771 | 119,941 | 36,763 | 3,242 | 994 | 0.0082 | 0.0053 | 15,288 |
| deepseek-v4.1-flash-1017 | cic_explicit | 16 | 0.333 | 184,489 | 69,790 | 11,531 | 4,362 | 0.0333 | 0.0230 | 31,335 |
| qwen3.8-flash | json | 48 | 1.000 | 402,174 | 32,206 | 8,379 | 671 | 0.0117 | 0.0042 | 14,084 |
| qwen3.8-flash | csv | 48 | 1.000 | 236,432 | 35,048 | 4,926 | 730 | 0.0086 | 0.0041 | 18,305 |
| qwen3.8-flash | toon | 48 | 1.000 | 264,824 | 36,729 | 5,517 | 765 | 0.0093 | 0.0044 | 11,707 |
| qwen3.8-flash | offu_v2 | 47 | 0.979 | 135,868 | 58,836 | 2,891 | 1,252 | 0.0091 | 0.0065 | 14,442 |
| qwen3.8-flash | cic | 45 | 0.938 | 123,203 | 71,411 | 2,738 | 1,587 | 0.0107 | 0.0082 | 25,989 |
| qwen3.8-flash | semantic | 44 | 0.917 | 136,738 | 58,826 | 3,108 | 1,337 | 0.0098 | 0.0070 | 17,068 |
| qwen3.8-flash | cic_explicit | 15 | 0.312 | 147,645 | 215,996 | 9,843 | 14,400 | 0.0818 | 0.0730 | 52,214 |

## What the table says

1. **Pooled, the cheapest format per correct answer at cold prices is CSV (0.0086).** TOON is
   0.0093, OFFU V2 0.0093, semantic 0.0091; CIC is 0.0104 and JSON 0.0122. CIC is cheaper than
   JSON but not cheaper than CSV, TOON or OFFU V2. Per model the order shifts: deepseek's
   cheapest is semantic (0.0082) then CSV (0.0086); qwen's cheapest is CSV/TOON (0.0086/0.0093)
   and CIC is second-worst (0.0107). No arm dominates both models.
2. **CIC's prompt saving is real and large; its output penalty is larger than JSON's.** Versus
   JSON, CIC saves ~6,400 input tokens per correct answer and spends ~930 more output tokens;
   at 5:1 that is a net saving, which is why CIC beats JSON on cost despite the lower accuracy
   (96−82 correct). Against CSV the same trade-off reverses: ~2,700 fewer input tokens, ~900
   more output tokens, crossover at r ≈ 3.
3. **Warm caching does not rescue the compressed formats against CSV/TOON.** Pricing all input
   at 0.1× leaves CSV cheapest (0.0034), TOON 0.0037, then semantic 0.0062, OFFU 0.0064, CIC
   0.0077. This is consistent with E20's warm-cache note: caching favours the formats that are
   already cheap on input (TOON/JTON there, CSV/TOON here). CIC's cost is driven by output, which
   caching cannot reduce.
4. **CIC-explicit is not a competitor.** 25 trials ended truncated and 20 errored
   (`finish_reason='length'`, content `None` — the same output-cap loop), so only 31/96 succeeded
   and its cost per correct answer is 3.9–9.5× the cheapest arm within a model.
5. **Failed attempts are charged in full.** Every format's cost includes its truncations and
   errors at full billed price; that is why CIC's 0.0104 is computed over 82 successes, not 96
   trials, and why CIC-explicit's cost explodes.

Two caveats: (a) the relay exposes no prompt-cache usage field, so the warm column is a bound
(100% cache hit), not a measurement; (b) the 119 duplicated calls and retried requests billed by
the provider are absent from the store, so these are lower bounds on the true bill.
