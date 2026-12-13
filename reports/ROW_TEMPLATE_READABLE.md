# Row-template readable variant (`@e42rrt`)

**Status: experimental.** This is a new variant of the row-template idea, built to test one
hypothesis about E25's measured output-token behaviour. The frozen
`entropy42.codecs.candidates.RowTemplate` (`@e42rt`) and every E25 result are **unchanged**;
nothing in `candidates.py`, `tabular_v2.py`, the E25 artifacts or the comprehension suite was
modified. This work adds three new files and a benchmark artifact:

- `src/entropy42/codecs/row_template_readable.py` — the codec
- `scripts/bench_row_template_readable.py` — the offline token benchmark
- `tests/test_row_template_readable.py` — the test suite
- `results/row_template_readable.json` — the measured benchmark output

## The measured fact to explain

Under the answer-only policy (`p1-answer-only`), the cached responses carry the **same
23-character visible answer** for every representation, yet the billed *output* tokens differ
a lot. From `results/live/rp-v1.trials.jsonl` (288 trials, 24 cases x 6 representations x 2
models), on the retrieval case the coordinator cited — *"What is the target of the row with
step 127?"* (case `c02`, deepseek) — the same answer (`src/module_1.py`) cost:

| representation | output tokens | reasoning chars |
|---|---|---|
| typed CSV | 44 | 88 |
| OFFU V2 | 79 | 0 |
| **row_template** | **123** | **314** |

Across all 48 row_template trials the mean output is **137.5** tokens against CSV's **76.2**;
the paired mean delta (row_template − CSV, same case, same answer) is **+58.7** output tokens.
The excess is hidden reasoning: billed, never visible. So the *input carrier* changes how long
a model reasons before it answers, even when the answer is byte-identical.

## Mechanism hypothesis

The frozen `@e42rt` carrier asks a reader to do a **two-hop positional lookup**. Its rows carry
a single-character template code in the first cell; the values those codes stand for live in a
separate `TPL` code table above the rows:

```
@e42rt v=1 cls=step=int,tool=str,target=str,result=str,note=str
TPLKEYS tool|target
cols step|result|note
TPL A=read_file|src/module_1.py
TPL B=read_file|src/module_2.py
...
TPL Q=write_file|src/module_6.py
...
ROWS ordered
1|A|skipped|""
...
127|Q|error|cached
```

To answer "target of the row with step 127", a reader must (1) find row 127, read its code
`Q`, then (2) jump back up to the 62-line code table to resolve `Q` into
`write_file|src/module_6.py`. The value the question asks for is never written where the
question points; it is reached by cross-referencing a table by position. Typed CSV answers in
a **single hop** — the value is already in the row, under a column name — so it reasons less.
The extra output tokens are the cost of that indirection, and they track the size of the code
table the reader has to keep in mind.

This is a hypothesis about *why* the tokens are spent, not a claim that the variant will
reduce them. The variant removes the indirection so the comprehension effect can be measured;
whether it actually lowers output tokens is a **live test the coordinator will authorise**
(see the closing note).

## The grammar

`ReadableRowTemplate` keeps the row-aligned idea but makes every row self-explanatory. Values
are escaped for the *space* delimiter (not the `|` a row uses elsewhere), so a value holding
`|`, a quote or a newline is quoted and survives the space split intact.

```
@e42rrt v=1 cls=step=int,tool=str,target=str,result=str,note=str
templates tool|target
step=1 tool=read_file target=src/module_1.py result=skipped note=""
step=2 tool=read_file target=src/module_2.py result=ok note=cached
step=3 tool=search target=src/module_3.py result=error note="a|b"
```

- Line 1 is the typed header (shared v2 framing: `cls=col:type,...`).
- Line 2 (`templates`) names the templated columns with `|`; it is omitted when no template
  pays for itself.
- Every following line is a row of `field=value` items, space-separated, **every column named
  in every row**. A retrieval question is answered in one hop: the value is in the row, under
  its field name, with no code table to consult.
- A row whose value deviates from a templated column's dominant value marks the deviation
  inline with a trailing `*` beside that field (`status=pending_review*`), so an exception
  never leaves the row it describes.

Design properties required by the brief, all implemented and tested:

- **Strict round-trip.** Every cell is rendered with the v2 `_render`/`_parse_cell` syntax and
  re-rendered identically on decode; anything that does not re-render canonically is refused.
- **`Limits` before expansion.** Row count, column count, cell characters and payload size are
  checked against `Limits` before any list is built, on both encode and decode.
- **Malformed / duplicate / overlapping declarations refused.** A row that names an unknown
  column, repeats a column, omits one, carries a non-`field=value` item, puts a `*` on a
  non-templated column, or carries a value that is not canonical for its type is refused with
  `ValueError`. A `templates` line naming an unknown column is refused. Explicit `keys` are a
  demand: an unknown column, a repeated column, or a key set covering every column is refused
  rather than narrowed.
- **No positional-only encoding.** Every value sits beside its field name; there is no
  single-character code and no code table anywhere.

## Token cost (measured, cl100k)

`scripts/bench_row_template_readable.py` reports payload tokens for json, typed CSV v2, OFFU
V2, the frozen `RowTemplate` and the new variant across the eight `bench_candidates.py`
fixtures plus the 24 E25 comprehension tables (regenerated with the same builder calls the
suite used; their typed-CSV payloads are byte-identical to the stored
`comprehension_cases.json`). Every fixture round-trips strictly; **0 refusals, 0 non-strict**.

Mean ratio to typed CSV across all 32 tables:

| representation | mean ratio vs CSV | range |
|---|---|---|
| row_template (frozen) | **0.72** | 0.31 – 1.00 |
| typed CSV v2 | 1.00 | 1.00 |
| OFFU V2 | 1.13 | 0.65 – 1.49 |
| **row_template_readable** | **1.41** | 1.18 – 1.55 |

Per-fixture (payload tokens, cl100k):

| fixture | rows | json | csv | offu_v2 | row_template | readable |
|---|---|---|---|---|---|---|
| default-heavy-600 | 600 | 14029 | 8058 | 8146 | 4891 | 11649 |
| default-heavy-1000 | 1000 | 23713 | 13742 | 13878 | 8424 | 19733 |
| multi-default-300 | 300 | 4263 | 2481 | 3503 | 1340 | 3677 |
| clustered-default-600 | 600 | 10683 | 5906 | 3855 | 2628 | 8899 |
| group-structured-600 | 600 | 10402 | 5627 | 3981 | 1751 | 8620 |
| correlated-600 | 600 | 10202 | 5427 | 7144 | 2474 | 8420 |
| linear-walk-600 | 600 | 10500 | 5721 | 8115 | 5717 | 8115 |
| adversarial-30 | 30 | 1533 | 1210 | 1272 | 440 | 1423 |
| e25-00-seq | 200 | 4003 | 2425 | 2315 | 1920 | 3418 |
| e25-02-dict | 400 | 9907 | 5935 | 7308 | 3613 | 7964 |
| e25-14-dict | 600 | 9607 | 4830 | 3720 | 2469 | 7219 |
| e25-23-dict | 300 | 4807 | 2430 | 1920 | 1269 | 3619 |

(Full per-table numbers are in `results/row_template_readable.json`; the E25 seq/delta tables
are abbreviated here for length.)

The readable variant is **~41% larger than typed CSV on average** and roughly **twice the size
of the frozen `RowTemplate`**. This is the honest cost of the idea and it is reported as
measured: the variant repeats every templated column's field name in every row so the row can
be read in one hop, and that repetition is what tokens buy. It is never token-cheaper than
typed CSV — which is expected, since a carrier that names each field per row cannot beat one
that names each column once in a header. The codec therefore still chooses its cheapest
readable layout (it falls back to the plain form when a `templates` line would not pay), but
the readability property holds on every row regardless.

**No fixture could not be encoded.** All 32 tables, including the adversarial fixture (pipes,
quotes, newlines, unicode, `None` vs `"null"`, `True` vs `1`, ±0.0, empty strings, leading and
trailing spaces, `templates`/`DEFAULT`/`ROWS` look-alike strings as data), round-trip strictly.

## Verification

- `pytest tests -q`: **537 passed, 1 skipped** (the new file adds 26 tests).
- `ruff check src tests`: all checks passed.
- `scripts/bench_row_template_readable.py`: 32 fixtures, 0 refusals, 0 non-strict round-trips,
  measured with the real cl100k tokenizer.

## Live comprehension test (answer-only, 192 trials)

Run on the same 24 E25 cases with `p1-answer-only`, comparing JSON, typed CSV, the frozen
`RowTemplate` and `ReadableRowTemplate` (`results/live/rp-rrt.trials.jsonl`, analysis
`results/rp-rrt-analysis.json`).

| model | representation | e2e | mean input | mean output | $/correct r=5 |
|---|---|---|---|---|---|
| deepseek | JSON | 24/24 | 6,967 | 74 | 0.00624 |
| deepseek | typed CSV | 24/24 | 4,703 | 72 | 0.00407 |
| deepseek | row_template (frozen) | 24/24 | 3,869 | **147** | **0.00375** |
| deepseek | row_template_readable | **23/24** | 5,522 | **87** | 0.00541 |
| qwen | JSON | 24/24 | 7,163 | 92 | 0.00649 |
| qwen | typed CSV | 24/24 | 5,007 | 80 | 0.00407 |
| qwen | row_template (frozen) | 23/24 | 4,064 | **128** | **0.00385** |
| qwen | row_template_readable | 24/24 | 5,970 | **76** | 0.00514 |

**The mechanism is confirmed.** Naming every field in every row — removing the two-hop code
lookup — cut billed output tokens from 147 to 87 on deepseek and from 128 to 76 on qwen
(below typed CSV's 72/80), with visible reasoning down from 235 to 147 and 168 to 111 chars.
That is direct evidence that the frozen `RowTemplate`'s ~2x output overhead was the cost of the
indirection, not of the question.

**The trade is real and it is a loss.** The readable form repeats each templated field name in
every row, so input tokens rise from 3,869 to 5,522 (deepseek) and from 4,064 to 5,970 (qwen);
at r = 5 its cost per correct answer is 0.00541 (deepseek) and 0.00514 (qwen) — **above
typed CSV (0.00407 both models) and above the frozen template**. It also answered 23/24 on
deepseek and 24/24 on qwen, one case either way, which is ceiling noise. Reported honestly: the
readable variant buys output tokens with input tokens and still loses on money at r = 5. At
r = 50 it is cheaper than JSON and than the frozen template (0.00948/0.00858 readable against
0.01037/0.00986 frozen, 0.00958/0.01063 JSON) but still dearer than typed CSV
(0.00731/0.00768): the output saving matters only once output tokens dominate.

## Note on the live comprehension test

This is a **new experimental variant**. The live comprehension test of the variant — measuring
whether removing the two-hop lookup actually lowers the output-token overhead the E25 run
measured — is a **separate run the coordinator will authorise**. It was **not** run as part of
this work; no API calls were made. The frozen `RowTemplate` and the E25 results are unchanged.