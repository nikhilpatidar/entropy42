# RowTemplate (`@e42rt`): frozen evaluation, measured overhead, and the readable variant

## The frozen codec: two-hop template-code indirection

`entropy42.codecs.candidates.RowTemplate` (`src/entropy42/codecs/candidates.py`, read-only
here) emits the grammar marked `@e42rt v=1 `. Columns that co-vary are declared once as
templates:

- Line 1 is the typed header (`cls=col:type,...`), sharing the v2 framing.
- `TPLKEYS` names the templated columns; each distinct value tuple they take together becomes
  one `TPL <code>=...` line in a code table above the rows, coded with single-character
  alphabet codes.
- Every row then sits under `ROWS ordered` carrying **its template code plus its remaining
  columns** — the code is in the row, beside the non-templated values, so a row is read, not
  reconstructed by position.
- Templates are used only for at most `max_template_width` columns and `max_template_rows`
  distinct tuples, and only when cheaper than the plain row-aligned layout; otherwise the
  codec falls back to the plain form. An explicit `keys` set is a demand and is refused if
  it cannot compress.

The consequence for a reader: a retrieval question is a **two-hop positional lookup**. To
answer "target of the row with step 127" a reader must find the row, read its code, then jump
back up to the code table to resolve the code into its values. The value is never written
where the question points. Typed CSV answers in one hop — the value is already in the row
under its column name.

The frozen evaluation is **preserved**: this report changes nothing in `candidates.py`, the
E25 artifacts, or the stored payloads; `@e42rt v=1` and every E25 result are unchanged.

## Measured output-token overhead vs typed CSV (rp-v1, `p1-answer-only`)

From `results/live/rp-v1.trials.jsonl` (288 trials; 24 row_template vs 24 csv per model,
same cases, same stored payloads, paired by case):

| model | repr | mean output tokens | mean input tokens | paired Δ output (rt − csv) | paired Δ input (rt − csv) |
|---|---|---|---|---|---|
| deepseek-v4.1-flash-1017 | row_template | 147.0 | 3868.8 | **+75.1** (higher in 23/24 cases) | −834.7 |
| deepseek-v4.1-flash-1017 | csv | 72.0 | 4703.5 | | |
| qwen3.8-flash | row_template | 127.9 | 4064.1 | **+47.5** (higher in 17/24 cases) | −943.2 |
| qwen3.8-flash | csv | 80.4 | 5007.3 | | |

Pooled across both models this is the 137.5 vs 76.2 mean-output figure quoted in
`reports/ROW_TEMPLATE_READABLE.md`. Two facts, both measured:

- **Output overhead is real and attributable to the indirection.** row_template bills roughly
  1.8x (deepseek) and 1.6x (qwen) the output tokens of typed CSV on identical cases with
  identical answers. The extra output is hidden reasoning, not a longer answer.
- **Input tokens drop substantially.** row_template is the cheapest carrier in the store on
  input: 3868.8 vs 4703.5 mean input on deepseek (−834.7 paired) and 4064.1 vs 5007.3 on
  qwen (−943.2 paired), consistent with the offline payload benchmark below.

## The readable variant (`@e42rrt`) experiment

`reports/ROW_TEMPLATE_READABLE.md` built an experimental variant, `ReadableRowTemplate`, that
removes the indirection: every row is a line of space-separated `field=value` items with
every templated column named in every row, so a retrieval question is answered in **one hop**
with no code table. It is a new variant only — the frozen `RowTemplate` and the E25 results
were not modified.

**Offline payload tokens** (`results/row_template_readable.json`, cl100k, 32 fixtures,
0 refusals, 0 non-strict round-trips), mean ratio to typed CSV:

| representation | mean ratio vs csv | range |
|---|---|---|
| row_template (frozen) | 0.72 | 0.31 – 1.00 |
| typed CSV v2 | 1.00 | 1.00 |
| OFFU V2 | 1.13 | 0.65 – 1.49 |
| row_template_readable | **1.41** | 1.18 – 1.55 |

The readable form repeats each templated field name in every row, so it is ~41% larger than
typed CSV on average and roughly twice the frozen template's size — the honest cost of one-hop
readability.

**Live test** (same 24 E25 cases, `p1-answer-only`, 192 trials; numbers as reported in
`ROW_TEMPLATE_READABLE.md`):

| model | repr | e2e | mean input | mean output | $/correct r=5 |
|---|---|---|---|---|---|
| deepseek | csv | 24/24 | 4,703 | 72 | 0.00407 |
| deepseek | row_template (frozen) | 24/24 | 3,869 | 147 | 0.00375 |
| deepseek | row_template_readable | 23/24 | 5,522 | **87** | 0.00541 |
| qwen | csv | 24/24 | 5,007 | 80 | 0.00407 |
| qwen | row_template (frozen) | 23/24 | 4,064 | 128 | 0.00385 |
| qwen | row_template_readable | 24/24 | 5,970 | **76** | 0.00514 |

Naming every field in every row cut billed output from 147 to 87 (deepseek) and 128 to 76
(qwen) — below typed CSV — confirming the mechanism: the frozen template's output overhead was
the cost of the two-hop indirection, not of the question. The trade, however, is a loss at
typical prices: input tokens rise from 3,869 to 5,522 (deepseek) and 4,064 to 5,970 (qwen),
and cost per correct at r = 5 is 0.00541 / 0.00514 — above typed CSV (0.00407 both models)
and above the frozen template. At r = 50 the readable form is cheaper than JSON and the frozen
template (0.00948 / 0.00858 readable vs 0.01037 / 0.00986 frozen, 0.00958 / 0.01063 JSON) but
still dearer than typed CSV (0.00731 / 0.00768): the output saving matters only once output
tokens dominate.

## Conclusion

- The frozen `@e42rt` evaluation is **preserved**; nothing was modified.
- The frozen template's measured ~2x output overhead vs typed CSV is **attributable to the
  two-hop code indirection**: removing it (readable variant) cuts billed output below CSV's.
- The readable form **trades input for output tokens** (mean input 5,522/5,970 vs frozen
  3,869/4,064; mean output 87/76 vs 147/128) and **loses on cost at typical output/input
  price ratios** — above typed CSV at r = 5 (0.00541/0.00514 vs 0.00407) — winning only at
  r = 50 against JSON and the frozen template, and never against typed CSV.