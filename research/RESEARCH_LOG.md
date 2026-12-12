# Research Log

Chronological record of decisions. Times are session-local and approximate; the ordering is
authoritative, the clock is not.

---

## 2026-12-09 — session 1

**23:19 — Repository located.** `/home/nick/research/entropy42`, git initialised, no commits.
Decision: work in place; do not commit until the user asks.

**23:20 — Environment audit.** Python 3.14.4; numpy/scipy/pytest present; no tiktoken,
hypothesis, tokenizers, transformers. Network reachable (pypi, GitHub API). API-related env
vars exist (ANTHROPIC_AUTH_TOKEN/BASE_URL/MODEL non-empty) — presence checked without printing
values, per the brief. Decision: no external calls; offline first.

**23:24 — Dependency installation.** `pip install --user` blocked (PEP 668); `venv` blocked
(no ensurepip). Decision: project-local `uv` venv; no system packages. (Recorded as F7.)

**23:26 — Plan and delegation.** Seven tasks created. Two background literature agents launched
(prose compression; theory/structured encodings), each instructed to verify URLs and never
fabricate. Later both failed with upstream 5xx (F6); work continued in-session.

**23:30 — Framework design decisions.**
- Fidelity enum separates exact reconstruction from task preservation; codecs declare which.
- Every codec pays for dictionary/legend; measurement records them separately.
- Ratios are against **minified** JSON (pretty JSON is a format artefact, F4).
- Token counts only from tiktoken; no estimates mixed into measured tables.

**23:38 — First `tabular.py` write.** Tool call was emitted malformed (~200 fragments); content
was rewritten in a single call. Lesson recorded informally: one well-formed write per file.

**23:45–23:55 — Codec implementations.** Raw/minified JSON, CSV, typed CSV, compact table,
RLE, delta, dictionary, and OFFU. Grammar rules: typed headers; structural marker lines;
lossless decode verified by property tests.

## 2026-12-10 — session 1 (continued)

**00:05 — First property-test run.** FAIL: 1 of 7 parametrisations. OFFU misparsed data cells
that looked like structural lines (`id=0..1`). Fix 1: strict `ID_RANGE` regex.

**00:15 — Second run.** FAIL: 7. New collisions (`DEFAULT 0`), plus decoders accepted garbage
payloads silently. Decisions: (a) explicit ` R ` prefix on every OFFU data row (~1 token/row,
measured); (b) strict typed-header validation everywhere; unrecognised lines raise. (F3.)

**00:25 — Tests green.** 18 → later 39 tests. Property tests over adversarial strings found all
three grammar bugs; this is the main argument for property-based testing of codecs.

**00:30 — Datasets.** Six families with answers computed from structure: users_defaults,
event_log, cat_lookup, numeric_grid, agent_state, incompressible. Decision: deliberately
include a redundancy-rich family and an incompressible family; report both.

**00:34 — Experiment E1 (first half).** cl100k + o200k. Artefact
`results/20261210T003406-tokenbench-f8fe362c412e.json`. Immediate observations: pretty JSON
1.33–1.94x minified; CSV ~0.44–0.60; OFFU 0.012 on users_defaults; RLE == compact_table.

**00:47 — Experiment E1 (second half).** gpt2 + p50k. Artefact
`results/20261210T004755-tokenbench-006f6f206e9b.json`. Same directions; prettier-JSON premium
worst on gpt2 (2.75x); cross-encoding spread for structural codecs ≤0.09.

**00:50 — Audit.** 240 cells, zero encode failures, zero lossless round-trip failures. OFFU
`event_log`/`cat_lookup` revealed as "partial, zero defaults" (id-range omission only) — recorded
so it is not misreported as rule compression.

**00:55 — Dataset and bench tests.** 39 tests pass, including guard rails (OFFU must be >0.5 on
incompressible data).

**01:05 — Literature verification.** Background agents dead (F6). Ten papers verified by direct
arXiv fetch: LLMLingua, LLMLingua-2, LongLLMLingua, Selective Context, Gist, AutoCompressors,
ICAE, Lost in the Middle, 500xCompressor, DroidSpeak. Two claimed references could not be
verified (activation-passing paper — the recalled ID resolved to an unrelated paper; Cache-to-
Cache). Search tool unusable (returns recollections, not results). Decision: cite only verified
items; document the limitation prominently.

**01:10 — Research documents.** `LITERATURE_REVIEW.md`, `PRIOR_ART.md`, `RESEARCH_GAPS.md`,
`THEORETICAL_LIMITS.md`, `HYPOTHESES.md`, `EXPERIMENTS.md`, `FAILURES.md`, `DISCOVERIES.md`,
`NOVELTY.md`, this log.

## 2026-12-10 — session 2: live E3 attempt (blocked), harness hardening

**Authorisation recorded.** `configs/eval_budget.json`: ≤144 scheduled trials, ≤200 requests
including retries, ≤600k input tokens, ≤100k output tokens, ≤$5, no automatic purchases,
`confirmed_by_user: true`. Prices set to the conservative Opus-class assumption ($15/M input,
$75/M output) because the endpoint is a relay and exposes no public pricing (probes of
`/pricing`, `/api/pricing` returned 404; `/v1/usage`, `/v1/me`, `/v1/balance` returned 404).

**Endpoint discovery.** `/v1/models` (authenticated, no tokens generated) lists 28 models; the
configured model `claude-opus-5-5` is present and declares `supported_endpoint_types:
["openai"]`. Every Claude-family model on this relay is OpenAI-route only, so the client now
detects the protocol and posts to `/v1/chat/completions` when declared. Without this check the
first call would have failed against `/v1/messages`.

**Blocker.** The first (and only) smoke call returned HTTP 200 whose *content* was an access
notice: the key has expired (expiry date 2026-11-28, i.e. twelve days before this session).
The notice also contained account details, which are deliberately not reproduced here. That
call cost, at most, 6 input and 52 output tokens by our ledger — under one cent at the assumed
prices — and produced no scientific data.

**Actions.** (1) Live calls stopped immediately, per the authorisation's own rule that work
must not proceed when spend/quota cannot be bounded reliably. (2) The cached response was
deleted so a quota notice can never be mistaken for a model answer. (3) The adapter now treats
access notices and `error` payloads as failures, never caches them, and counts them against
the request budget. (4) The research moved to the offline programme: OFFU V2 and non-tabular
domains.

**Note for the operator.** To run E3, the credential at the configured endpoint must be
renewed. No attempt was made to bypass it, switch credentials or purchase anything. The
prepared command is:
`.venv/bin/python scripts/run_comprehension.py --budget configs/eval_budget.json --rows 60 --bank-rows 30`
(144 trials, projected ≈$4.6 at the assumed prices; it refuses to start if the projection
exceeds the cap).

---

## Standing decisions

1. **No external API calls without an explicit budget.** The harness for E3 will enforce hard
   caps and cache responses; the experiment remains unexecuted until authorised.
2. **Ratios always name baseline and encodings.** No bare "X% compression".
3. **Synthetic data is labelled synthetic.** Generalisation to real data requires E7.
4. **Refusals are results.** Codecs that cannot represent data losslessly raise; the harness
   records them rather than coercing.
5. **Commit only on request.**
