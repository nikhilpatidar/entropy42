# Discoveries (evidence-supported)

Each entry is a factual claim with the experiment that supports it, its scope, and what would
undermine it. Nothing here establishes the project's success criterion yet: all results are
token counts on synthetic data with OpenAI tokenizers, and comprehension is unmeasured.

---

## D1 — The cost of JSON formatting is 1.33–2.75× the minified form, depending on tokenizer
**Claim.** For identical documents, pretty-printed JSON (`indent=2`) costs 1.33–2.75× the
tokens of minified JSON across the four OpenAI encodings tested.
**Evidence.** E1: ranges per family — 1.937–2.748× (`users_defaults`), 1.800–2.423×
(`event_log`), 1.826–2.391× (`cat_lookup`), 1.794–2.328× (`numeric_grid`), 1.704–2.283×
(`agent_state`), 1.333–1.550× (`incompressible`). Worst case gpt2 on `users_defaults` (2.748×).
**Scope.** Structured documents; four OpenAI encodings; synthetic generators.
**Undermined by.** Evidence that production prompts use pretty JSON heavily (which would make
this a practically important, not merely illustrative, result) — or a tokenizer in which the
premium is much smaller (not observed in the four tested).
**Why it matters.** It gives a precise, citable number for "just minify it", and it is the
breakdown point for any compression claim measured against pretty JSON.

## D2 — Lossless delimited encodings cut 40–56% of minified-JSON tokens on random tables, stably across tokenizers
**Claim.** CSV/TSV-style encodings with a typed header achieve ratio 0.44–0.60 of minified
JSON on tables whose values are effectively random, with cross-encoding spread ≤0.09.
**Evidence.** E1: `users_defaults` 0.438–0.506; `cat_lookup` 0.523–0.566; `numeric_grid`
0.565–0.585; `agent_state` 0.574–0.680; `event_log` 0.594–0.600. The largest spread is
`agent_state` CSV (0.574 cl100k vs 0.680 gpt2), which is explained by gpt2 splitting
identifier-like strings.
**Scope.** Tables of scalars; OpenAI encodings; synthetic data.
**Undermined by.** A comprehension experiment showing the tokens saved are not equalled by
accuracy (E3 pending) — or a tokenizer family (Llama/Qwen) where the advantage shrinks
(G6 untested).
**Why it matters.** This is the *honest* size of the format win, measured against the
strongest zero-cost baseline rather than against pretty JSON.

## D3 — Defaults-and-exceptions collapses a redundant table by ~81× beyond minified JSON, with the legend counted
**Claim.** For a 1,000-row table where ≥98.8% of cells follow three column defaults and 12 rows
deviate, the OFFU representation is 198 tokens (cl100k), 199 (o200k), 220 (gpt2, p50k) — ratio
0.012–0.014 of minified JSON (16,008–16,196 tokens) and ~145–157× smaller than pretty JSON.
**Evidence.** E1; payload inspected: `id=1..1000`, three `DEFAULT` lines, `key=id`, 12 `EXC`
lines. The 43-token (cl100k) legend is reported separately and included in the break-even
analysis; amortised over reuse it is negligible.
**Scope.** Synthetic redundancy; exact reconstruction verified; **comprehension not tested**.
**Undermined by.** A model that cannot read the rule (H7) — in which case the result is "smaller
bytes, unusable prompt", which is exactly the distinction the project insists on.
**Why it matters.** It establishes the upper end of the achievable range and the shape of the
trade: the win is governed by the number of exceptions, not the number of rows.

## D4 — Row-level RLE is a false baseline; column-wise delta is the right tool for logs
**Claim.** On a 400-row log with 138 status runs, row RLE equals the plain delimited table
(0.601 both) while delta-encoding the id and timestamp columns reaches 0.452.
**Evidence.** E1: `rle` and `compact_table` are identical to three decimals on every family;
`delta` 0.452 (cl100k/o200k), 0.469 (gpt2/p50k) on `event_log`.
**Scope.** Logs where monotone int columns dominate the variability; synthetic.
**Undermined by.** A log whose rows are byte-identical in runs (e.g. duplicated poll results),
where RLE would win — a case we did not generate.
**Why it matters.** It redirects the "compress logs" effort from row duplication to column
structure, a concrete design lesson.

## D5 — Symbol substitution pays only where long strings repeat
**Claim.** A tokenizer-aware dictionary achieves 0.472–0.536 on `agent_state` (vs 0.574–0.680
CSV) but exactly CSV ratios on `cat_lookup` and other short-string families.
**Evidence.** E1 `dict` row; the selector declined substitutions whose token savings were
non-positive.
**Scope.** Synthetic; one dictionary implementation; symbol opacity's effect on comprehension
untested.
**Undermined by.** Evidence that short-string substitution pays once vocabulary is shared
across a prompt set (our test is per-document).
**Why it matters.** It shows the dictionary cost model works (it refuses unprofitable symbols)
and identifies the regime where a shared, amortised dictionary could matter.

## D6 — The incompressible floor is ≈0.82 of minified JSON
**Claim.** Random 24-character identifiers compress to no better than 0.815–0.843 of minified
JSON; below that, savings come only from removing syntax and headers.
**Evidence.** E1 `incompressible`: csv 0.818–0.833; offu 0.815–0.826; compact/typed/rle/delta/
dict 0.819–0.843.
**Scope.** Uniform random strings over 62 characters; the bound is general (`THEORETICAL_LIMITS`
§3) but the exact floor is tokenizer-dependent.
**Why it matters.** It calibrates what "compression" can mean for high-entropy data and is a
built-in guard against overstated claims.

## D7 — Fidelity is now machine-checked at scale
**Claim.** 240 codec×dataset×encoding cells all decoded to the original documents, with zero
failures, under an independent audit; plus 39 unit/property tests including 300-example
adversarial round-trips.
**Evidence.** E1 audit script (0 failures); E2 (`39 passed`).
**Scope.** Homogeneous scalar columns; OFFU refuses mixed types by design; mixed-type CSV is
lossy and documented.
**Why it matters.** Every token number in this repository is attached to a verified lossless
(or explicitly lossy) codec, which is a precondition for the comprehension study to mean
anything.

## D8 — The structural win replicates on real data, but shrinks to a few percent against strong baselines
**Claim.** On a 2,000-row sample of UCI Bank Marketing, the delimited encodings beat minified
JSON by 53–58%, but OFFU beats the best strong baseline (dictionary encoding) by only 1.29%.
**Evidence.** E7 (`results/20261210T015824-tokenbench-dc8ee23ceff8.json`). cl100k: minified
242,838; CSV 113,787 (0.469); delta 112,813 (0.465); dict 110,412 (0.455); OFFU 108,988
(0.449). With its 43-token legend counted, OFFU is 109,031 (0.449) — a 1.25% advantage over
dict. gpt2 shows the same ordering (OFFU 115,319 vs dict 121,660; 5.2%).
**Scope.** One dataset, one sample, two encodings checked in detail.
**Why it matters.** It is the honest size of the effect: the large ratios are format savings
available to any tabular encoding; the rule representation adds a small increment on real data.
Any claim of a breakthrough is refuted by this number.

## D9 — The saving is structural syntax, not repeated key names; and "punctuation share" is data-dependent
**Claim.** Replacing real column names with single-letter names changes cl100k token counts by
**exactly 0%** on six synthetic families and by 14.0% on the real table. Object/array syntax
accounts for 18–56% of the JSON token count. Punctuation-only tokens are 15–50% of JSON tokens
on these tables, not the ~5% reported on long-string data.
**Evidence.** E8 (`results/savings-03976604fde0.json`).
**Interpretation.** cl100k maps common key names to single tokens, so shortening them cannot
save anything; the win comes from removing the per-object key slot, quotes, braces and commas.
A collaborator measured ~5% punctuation-only tokens on three-column long-string records; our
tables have short values where `{"`, `":` patterns tokenize separately. Both measurements are
correct for their data, which is why the generalized phrase "punctuation costs X%" must not be
used. **This corrects an earlier draft claim that repeated key strings drove the saving.**
**Undermined by.** A tokenizer (or language) where key names are not single tokens — e.g.
dotted names, as the real table shows.

## D10 — Token-aware default selection roughly halves the real-data representation
**Claim.** Replacing V1's fixed 85% coverage rule with a greedy search that prices each
column's defaulting in *measured tokens*, and storing exceptions per column instead of per row,
cuts the Bank Marketing representation from 108,988 to 53,684 tokens (0.493×) and `event_log`
from 4,834 to 3,024 (0.626×); it also improves the redundant synthetic table (198 → 126).
**Evidence.** E9 (`results/offu_v2-0cc4bd052750.json`), zero round-trip failures, plus
property tests over adversarial tables.
**Scope.** cl100k tokens; synthetic + one real dataset; comprehension untested.
**Undermined by.** Evidence that the denser representation is unreadable (E3), in which case
the token win is purchased at a comprehension cost — the central open question.
**Why it matters.** It shows the fixed threshold was leaving roughly half the available
savings on the table on real data, and that column-grouped exceptions — not per-row JSON —
are the right encoding for scattered deviations.

## D11 — Automatic selection beats any single codec's average but does not compose
**Claim.** A portfolio that prices minjson, compact, OFFU V1 and OFFU V2 per document picks a
different winner on every dataset (V2 on 3 of 7, V1 on 2, compact on 2), for the cost of one
header line, and always round-trips.
**Evidence.** E10; `tests/test_auto_codec.py`.
**Limitation.** It selects **one** codec for the whole table, so it cannot combine a
delta-friendly column with a dictionary-friendly one. E11 shows the cost of this directly on
logs (0.634 achieved; per-column mixing is the obvious next step).

## D12 — Compression principles do not transfer to text without a structural precondition
**Claim.** Line-level dictionary/RLE makes source code, diffs and logs **larger** (1.36–1.61×
raw). Columnar transposition helps only when columns are redundant: 0.914 on a varied log,
0.634 on a repetitive one. Table codecs refuse all of these documents.
**Evidence.** E11 (`results/text_domains-46f451fb8b41.json`).
**Scope.** One synthetic diff, two synthetic logs, three real source files, one nested JSON.
**Undermined by.** A text codec that exploits *near*-repetition (templates with slots), which
we have not implemented; the negative applies to exact line repeats, not to structured logs in
general.
**Why it matters.** It bounds the project's claims: the tabular machinery is not a general
compressor, and "AI-native compression" cannot mean "apply the table codec everywhere".

---

## What is not yet discovered

- Whether any of these representations is actually **readable** by a model (E3 blocked on
  budget).
- Whether the token wins hold on **real** data (E7 planned).
- Whether they hold for **non-OpenAI** tokenizers (G6 blocked on tokenizer files).
- Whether defaults-and-exceptions helps a model **reason**, as opposed to save bytes (H7).

## D13 — Observed comprehension differences are small, unsupported, and confounded by output budget
- Phase IV: json 15/18 vs offu_v2 13/18 (11.1 pp). Not significant AND not equivalence.
- After removing the 220-token budget confounder (E13), offu_v2 reached 6/7 on the same cat_lookup/event_log questions (E15), matching v3.
- The only consistent format-specific harm observed is delta (9/15 deepseek; 3/6 on qwen, glm, MiniMax), with models reading differences as ids.
- Counting recall failures are format-independent and dominate the error budget.

## D13 — CIC is the smallest tested lossless encoding on every table family (offline)
**Claim.** Across 20 datasets (six synthetic families, 12 fresh-seed tables, UCI bank sample), CIC's payload averages 0.322 of minified JSON, below typed CSV 0.579, ONTO 0.609, TOON 0.668, JTON 0.785 and OFFU V2 0.457; it is smaller than the best external format on 20/20.
**Evidence.** E17, `results/competitive-202610*065211-5070896aff2d.json`, 0 failures in 200 cells.
**Scope.** cl100k; flat scalar tables; payload only (prompt and comprehension in E20).
**Undermined by.** A tokenizer family where rule syntax costs much more, or live comprehension showing the denser form is unreadable.
**Why it matters.** It is the *payload* size of the effect, not yet a benefit.

## D14 — The CIC gain is column selection + rule modes, not global search
**Claim.** Disabling 1-opt local search changes no dataset (mean ratio 0.322 → 0.322). Removing rule modes (seq, deflt) raises the mean to 0.413; restricting to conventional column modes (raw/dict/rle) gives 0.437.
**Evidence.** E17 ablation columns.
**Undermined by.** A larger table where greedy misses a joint improvement; none found in 20 datasets.
**Why it matters.** No search-algorithm novelty may be claimed; the effect is the encoding vocabulary plus per-column choice.

## D15 — A plain-delta bug existed and is fixed; prior conclusions survive
**Claim.** CIC's `delta` mode was anchored at every row for an unknown period (equivalent to `raw`); `dadelta` and `seq` were correct. After the fix, round-trip holds and the 92-test suite passes.
**Evidence.** `scripts/debug_delta.py`, regression test, E17 reruns unchanged on the six families.
**Why it matters.** It locates the earlier "delta is dead code" behaviour and prevents a false "delta is useless" conclusion.

## D16 — The counting structure is real but needs exception-set intersection
**Claim.** In a default-heavy table, a count equals n minus the rows deviating from a column default, and CIC stores exactly that deviation list; CIC's payload at n=1000 is 175 tokens vs 7,012 for typed CSV. However, a question about one column's count is not n minus *all* exceptions: other columns contribute independent exceptions, so the model must intersect exception sets.
**Evidence.** E19; CIC exception section = 86–94% of its payload at n≥300.
**Undermined by.** Live data showing models fail to use the structure (that is exactly the E20 test).
