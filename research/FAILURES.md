# Failures and Negative Findings

Negative results are first-class here. Each entry states what was tried, what was observed,
why, and what changed as a result. Numbers come from Experiment E1 (see `EXPERIMENTS.md`).

---

## F1 — Row-level RLE does not compress real logs
**Tried.** `RLECodec`: collapse consecutive identical rows to `RUN n …`.
**Observed.** On `event_log` (400 rows, 138 runs of equal *status*), RLE is 0.601 of minified
JSON — exactly equal to `compact_table` (0.601) on every encoding. No two consecutive rows are
equal because `id` and `t` change on every row.
**Why.** Run structure in logs is usually per-column (status), never per-row; a row-level
codec cannot see it.
**Changed.** H4 recorded as a supported negative; the honest baseline for logs is column-wise
delta (0.452), and any future RLE must be column-scoped. This is a warning against the common
intuition that "logs are repetitive, so RLE will help".

## F2 — Defaults-and-exceptions is not a general-purpose win
**Tried.** `OffuCodec(coverage=0.85)` on every family.
**Observed.** Compared with the strong CSV baseline: `cat_lookup` 0.528 vs 0.523 (+1%),
`numeric_grid` 0.586 vs 0.580 (+1%), `incompressible` 0.826 vs 0.818 (+1%), `agent_state`
0.701 vs 0.588 (+19%). On `event_log` and `cat_lookup`, OFFU emitted **zero defaults** —
its mode was "partial with no defaults", and its only saving was omitting the contiguous id,
partly cancelled by the per-row ` R ` prefix (0.60 vs 0.60 on cl100k; 0.549 vs 0.594 on
gpt2/p50k, where gpt2 tokenizes digits differently).
**Why.** When no column has a dominant value, the rule is empty and the format becomes a
heavier CSV.
**Changed.** The hypothesis "OFFU is a better general table format" is **refuted**. OFFU must
be selected per-dataset by a redundancy test; the codec is not a default. A hybrid selector
(Approach F) is justified by this failure, not by aesthetics.

## F3 — Ambiguous marker grammars, found only by property tests
**Tried.** First OFFU design recognised structural lines by prefix (`id=…`, `EXC …`,
`DEFAULT …`).
**Observed.** Hypothesis produced four distinct collisions in sequence: a data row whose cell
was `"id=0..1"` was parsed as an id range; `"id=.."` crashed the range parser; `"DEFAULT 0"`
was parsed as a default line; an `EXC`-looking cell required quoting. Each fix exposed the
next.
**Why.** Data can equal any marker; a grammar that is unambiguous only for "ordinary" data is
not unambiguous.
**Changed.** Every OFFU data row now carries an explicit ` R ` prefix, and unrecognised lines
raise instead of being guessed. Cost: ~1 token/row (measured; it is included in all OFFU
numbers). Lesson: **grammar ambiguity is a correctness bug, and property-based tests are how
you find it.** A claim of losslessness without adversarial tests would have been false.

## F4 — Pretty-printed JSON is not a compression baseline
**Tried.** Using `json.dumps(indent=2)` as "JSON".
**Observed.** Pretty JSON costs 1.33–2.75x minified depending on encoding (worst on gpt2/p50k,
where spaces and newlines fall on separate tokens).
**Why.** Indentation is formatting, not data.
**Changed.** All ratios in this repository are against **minified** JSON; pretty JSON is
reported only to quantify the formatting premium. Ratios computed against pretty JSON would
have inflated every saving by ~1.8x on average. Anyone comparing against "JSON" without
specifying formatting is comparing against an unspecified number.

## F5 — Incompressible data wins only through syntax removal
**Tried.** All codecs on 200 rows of random 24-character identifiers.
**Observed.** Best ratio 0.815 (OFFU, gpt2) / 0.816 (CSV, cl100k); several codecs are *worse*
than CSV (compact_table 0.843).
**Why.** There is nothing to compress; the residue is header and punctuation removal, as the
Shannon bound in `THEORETICAL_LIMITS.md` §3 predicts.
**Changed.** The incompressible family is now a guard rail in the test suite (`offu ratio >
0.5`), so a future "improvement" that silently drops data will be caught.

## F6 — External literature agents repeatedly failed
**Tried.** Two background research agents for the literature review.
**Observed.** Both failed with upstream 503/502 errors on every attempt; a narrowed retry also
failed. The live web-search tool returned model recollections rather than results (and said so),
including one wrong arXiv ID that resolved to an unrelated paper.
**Changed.** References were verified by direct fetch of arXiv pages (10 verified), and
everything else is listed as unverified in `LITERATURE_REVIEW.md`. The limitation is stated in
the review itself. No claim depends on an unverified source.

## F7 — Toolchain constraints forced a layout choice
**Observed.** System Python is PEP 668 "externally managed" and lacks `ensurepip`; a global
install would have violated the brief's constraint against unnecessary system-wide software.
**Changed.** A project-local `uv` venv (`.venv/`, git-ignored). Documented in
`docs/REPRODUCTION.md` so the environment can be rebuilt.

## F8 — OFFU's "full" mode has a narrow applicability window
**Observed.** Full mode requires every column defaulted at ≥85% and, if an `id` column exists,
a contiguous id range. Tables with a unique non-contiguous key fall back to "partial" and lose
the rule win.
**Changed.** Documented as a scope limit; a future variant could encode id sets by a delta
list, but that is unbuilt and unmeasured, so it is not claimed.

## F9 — Line deduplication fails on realistic text
**Tried.** `LineDedup`: unique lines get ids, body is a run-length list of ids.
**Observed.** Ratios to raw text: source code 1.61×, git diff 1.43×, CI log 1.36×,
repetitive CI log 1.42× (E11). Every case is a loss.
**Why.** The dictionary repeats each unique line once (it already appeared once) and adds an
index per line; when lines are not byte-identical — varying timestamps, hunk-specific values —
nothing is deduplicated and both costs are paid.
**Changed.** Recorded as a negative. The follow-up (columnar transposition) is only a partial
remedy, and the remaining gap is per-column coding.

## F10 — OFFU V2 loses to V1 on two datasets
**Observed.** `cat_lookup` 3,775 vs V1's 3,644 (+3.6%); `incompressible` 6,587 vs 6,455
(+2.0%). On both, V2 either defaults a low-value column (`tier`) or falls back to a compact
table whose ` R `-prefixed rows are slightly heavier than V1's layout.
**Why.** A single greedy pass with whole-payload re-pricing is locally optimal, not globally;
and V2's row format is not always leaner than V1's.
**Changed.** The `AutoCodec` portfolio (E10) recovers these losses by choosing per document.
The deeper fix — per-column codec choice inside one payload — is specified but unbuilt.

## F11 — Live E3 could not run: endpoint credential expired
**Observed.** The configured endpoint accepted the request and returned HTTP 200 whose body
was an access notice stating the subscription expired on 2026-11-28. No model output was
produced; one smoke request was spent (6 input / 52 output tokens by our ledger).
**Changed.** Live calls stopped immediately; the cached notice was deleted; the adapter now
treats access notices as errors and never caches them. E3 remains unexecuted and is reported
as blocked, not as a result.

---

## Lessons carried forward

1. **Test the grammar adversarially before trusting a lossless claim** (F3).
2. **A strong baseline can be a plain format; beating JSON is easy, beating CSV is not** (F2, F4).
3. **Run-level repetition is an intuition, not a fact** (F1).
4. **When a tool fails, record the failure and scope the claim** (F6).
5. **If a representation's comprehension is untested, do not describe it as "usable" — describe
   it as "smaller"** (all of the above).
