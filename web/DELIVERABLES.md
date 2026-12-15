# Entropy42 Website — Deliverables

Status as of the parity/screenshot pass. Every claim below is backed by a check
that runs in this repo; nothing here is estimated.

## What was built

- React + TypeScript + Vite + Tailwind site in `web/`, four hash-routed pages:
  Home (live compression example), Playground (CSV/TSV/JSON input, format and
  question controls, copy/download), Benchmarks (experiment/model/ratio filters,
  cost/correct table, Pareto scatter, cost-basis toggle), Docs (searchable).
- TypeScript port of the Python v2 grammar (`src/lib/engine.ts`): TypedCSVv2,
  OffuV2Strict, MinifiedJSON and the auto selector, plus quote-aware escaping
  and a large-integer-preserving delimited parser.
- Built output committed at `web/dist/` with `.nojekyll` and **relative** asset
  URLs (`base: './'`), so it works at `https://nikhilpatidar.github.io/entropy42/`
  and under any subpath.

## Engine parity (proven, not claimed)

- `web/scripts/generate_parity_fixture.py` runs the **real Python codecs**
  (`TypedCSVv2`, `OffuV2Strict`, `MinifiedJSON`) and the real `optimize` selector
  over 12 sample tables (escapes, quotes, pipes, newlines, nulls, all-null and
  str-with-null columns, floats, ints incl. MAX_SAFE_INTEGER, modal ties,
  defaulting, undecodable-X-line inputs, unicode, empty table) and records every
  payload, round-trip verdict and selection in
  `web/scripts/fixtures/engine_parity.json`.
- `web/scripts/parity_check.cjs` re-encodes every sample with the TypeScript
  engine and requires byte-identical payloads, identical round-trip verdicts and
  identical auto-selection: **115 checks, 0 failures**.
- `tests/test_web_data.py::test_engine_parity_with_python` runs that harness
  inside pytest (compiles `src/lib` with the project's tsc first).

The fixture pass found and fixed real porting bugs: escape's `need` test,
Python `repr()` float formatting, percent-encoding of header column tokens,
the all-null column type rule, X-line double-escape semantics, the
`10=trial` range-parse bug, and minified-JSON float rendering.

## Browser evidence

- `web/scripts/browser_test.py` serves `web/dist/` over HTTP, drives headless
  Chrome via CDP, and captures all 4 pages at eight viewports: 320x568,
  360x740, 375x667, 390x844, 412x915, 430x932, 768x1024 and 1440x900.
- `web/tests/layout_checks.py` holds the assertions made at every viewport:
  no horizontal overflow, no touch target under 44x44 CSS px, no text field
  below 16px (iOS Safari zooms the viewport below that), no fixed-height panel
  that traps its content, and every key control visible and clickable.
- Evidence: 72 PNGs in `web/screenshots/` plus `console_errors.json`.
- Latest run: **32 page loads, 0 console/page errors; 128 interaction checks
  and 460 layout checks, 0 failed.**

## Tests

`.venv/bin/python -m pytest tests/test_web_data.py -q` — **12 passed**:
benchmark data shape, web copy equality, dist/index/assets/.nojekyll presence,
relative asset URLs, engine-parity fixture coherence, and the parity harness
itself (skipped only if node/tsc are absent).

## Known limitations (deliberate, documented)

- **Token counts show "unavailable" in the browser.** No cl100k tokenizer runs
  in the page, and no count is estimated. The auto selector ranks candidates by
  character cost when no tokenizer is supplied (the same fallback the Python
  codec uses with `counter=None`); payloads and selection are real, token
  figures are simply not shown. The fixture harness proves selection parity
  against the Python selector under a character counter.
- **JS numeric limits** (recorded in the fixture metadata): whole-valued floats
  and `-0.0` are indistinguishable from ints after `JSON.parse`, and integers
  above `Number.MAX_SAFE_INTEGER` lose precision. Those inputs are excluded from
  parity samples; the Python engine handles them.
- **Monaco** is installed but the Playground uses a plain textarea; the Web
  Worker (`src/workers/encode.worker.ts`) exists but pages call the engine
  directly.
- The upstream Python codec has a real defect this port faithfully mirrors:
  an offu_v2 exception value containing spaces or quotes produces an X-line the
  Python decoder rejects (`compress` raises `DecodeError`). The fixture records
  this case; the TS auto selector refuses the candidate the same way.

## Files

```
web/
├── src/                      # app + engine port (TypeScript)
├── dist/                     # committed GitHub Pages artifact (relative URLs)
├── public/data/benchmark.json# verified copy of site/data/benchmark.json
├── scripts/
│   ├── generate_parity_fixture.py   # Python -> fixture
│   ├── fixtures/engine_parity.json  # generated ground truth
│   ├── tsconfig.parity.json
│   ├── parity_check.cjs             # TS vs fixture comparison
│   ├── browser_test.py              # CDP screenshots + console-error tally
│   └── verify_build.py
├── screenshots/              # 72 PNGs + console_errors.json
├── tests/                    # layout assertions + pytest shim
├── BUILD_SUMMARY.md
└── DELIVERABLES.md
tests/test_web_data.py        # 12 tests
```

## Regenerating evidence

```bash
.venv/bin/python web/scripts/generate_parity_fixture.py   # needs tiktoken-free engine only
cd web && npm run build
node scripts/parity_check.cjs                             # after tsc -p scripts/tsconfig.parity.json
.venv/bin/python web/scripts/browser_test.py              # needs chrome + websocket-client
.venv/bin/python -m pytest tests/test_web_data.py -q
```