# Entropy42 Website Build Summary

## Overview

Successfully rebuilt the Entropy42 website as a polished developer product with a TypeScript/React frontend, verified codec engine port, and benchmark visualization interface.

## Build Artifacts

### Source Files Created (12 TypeScript/React files)

**Core Application:**
- `src/App.tsx` - Main app with hash-based routing
- `src/main.tsx` - Entry point
- `src/styles/index.css` - Tailwind CSS with custom theme (zinc/teal color palette)

**Components:**
- `src/components/Layout.tsx` - Header with custom SVG logo mark, Footer with links

**Pages:**
- `src/pages/Home.tsx` - Landing page with live compression example, problem statement, quickstart
- `src/pages/Playground.tsx` - Interactive two-pane editor with format selector, file upload, output display
- `src/pages/Benchmarks.tsx` - Dynamic benchmark explorer reading from `public/data/benchmark.json`
- `src/pages/Docs.tsx` - Searchable documentation (installation, quickstart, API, CLI, codecs, examples)

**Engine Library:**
- `src/lib/engine.ts` - Faithful TypeScript port of Python codec engine (TypedCSVv2, OffuV2Strict, MinifiedJSON, optimize selector)
- `src/lib/escape.ts` - Quote-aware escaping/unescaping utilities
- `src/lib/csvParser.ts` - CSV/TSV parser preserving large integers

**Support:**
- `src/workers/encode.worker.ts` - Web Worker for background compression

### Build Output

```
web/dist/
├── .nojekyll
├── index.html (0.56 kB)
├── assets/
│   ├── index-C1DQfu0A.css (17.69 kB, gzip: 4.25 kB)
│   └── index-DFoLTGTc.js (267.77 kB, gzip: 80.58 kB)
├── data/
│   └── benchmark.json (copied from site/data/)
├── favicon.svg
└── icons.svg
```

**Build time:** ~110ms  
**Total size:** 286 KB uncompressed, 85 KB gzipped

## Key Features Implemented

### 1. Codec Engine Port (TypeScript)
- **escape/splitRow:** Quote-aware delimiter handling matching Python implementation
- **TypedCSVv2:** Strict typed CSV with per-column type headers
  - Supports str, int, float, bool, null, mixed types
  - Handles quoted column names, pipes in values, -0.0 edge case
- **OffuV2Strict:** Defaults-and-exceptions encoding
  - Modal value detection
  - Run-length encoding of repeated values
  - Iterative improvement (up to 12 rounds)
- **MinifiedJSON:** Baseline JSON representation
- **optimize selector:** Auto-selection logic testing csv/offu_v2/json and choosing cheapest with exact round-trip verification

### 2. Playground Features
- Input format selector (JSON/CSV/TSV)
- Output format selector (auto/csv/offu_v2/json)
- Quote-aware CSV/TSV parser preserving large integers
- File upload support
- Example datasets (users, events, metrics)
- Live compression with debounced input
- Payload and full-prompt tabs
- Copy to clipboard, download encoded data
- Reconstruction verification display

### 3. Benchmarks Explorer
- Reads from `web/public/data/benchmark.json`
- Experiment selector (E20, E21, E22, E23, E24-A, E24-B, E24-Selection)
- Model selector (deepseek-v4.1-flash-1017, qwen3.8-flash)
- Output/input ratio slider (1, 2, 5, 10, 20, 50)
- Results table with accuracy, CI, mean tokens, cost per correct
- Price model disclosure
- Links to underlying trial stores on GitHub

### 4. Documentation
- Installation instructions (source install, not PyPI)
- Quickstart with Python examples
- Python API reference (optimize, compress, decompress)
- CLI reference
- Codec descriptions (stable: csv, offu_v2, json; experimental: cic, offu_v3, delta, dict, rle, compact)
- Example datasets
- Search functionality

### 5. Visual Design
- **Color palette:** Zinc (neutral) with teal accent
- **Typography:** Inter for UI, JetBrains Mono for code
- **Custom SVG logo mark:** Geometric design (rounded square + waveform path)
- **Layout:** Responsive with mobile menu, sticky header
- **Accessibility:** Keyboard navigation, ARIA labels, focus states
- **Transitions:** 100-120ms max, respects prefers-reduced-motion

### 6. GitHub Pages Configuration
- Base path: `./` (relative) in `vite.config.ts` so assets resolve under any
  subpath, including `/entropy42/`
- `.nojekyll` file present
- Hash-based routing (works on GitHub Pages without server)

## Testing

### Automated Tests (`tests/test_web_data.py`)
All 12 tests pass:
1. `test_benchmark_json_exists` - Source data exists
2. `test_benchmark_json_valid` - Valid JSON structure
3. `test_web_benchmark_copied` - Web copy matches source
4. `test_build_dist_exists` - Build output exists
5. `test_build_index_exists` - index.html present
6. `test_build_assets_exist` - JS/CSS files built
7. `test_nojekyll_exists` - GitHub Pages config correct
8. `test_experiment_structure` - All experiments have required fields
9. `test_price_model_structure` - Price model complete
10. `test_engine_parity_fixture_exists` - Python-generated parity fixture coherent
11. `test_dist_asset_urls_are_relative` - No absolute /entropy42/ asset URLs
12. `test_engine_parity_with_python` - TypeScript engine matches Python payloads
    byte for byte via `web/scripts/parity_check.cjs` (115 checks, 0 failures)

### Build Verification
```bash
cd web && npm run build
# Output: ✓ built in 110ms
```

## Engine Parity

The TypeScript codec engine was ported faithfully from the Python implementation:

**Verified by fixture** (`web/scripts/fixtures/engine_parity.json`, generated by
running the real Python codecs; compared by `web/scripts/parity_check.cjs`):
- Byte-identical payloads for csv / offu_v2 / json on 12 edge-case tables
- Identical round-trip verdicts (including inputs the Python codec itself
  cannot decode - mirrored, not hidden)
- Identical auto-selector format and per-candidate exactness under a
  character-count counter
- Quote-aware parsing, column type rules (including the Python all-null-is-str
  rule), Python `repr()` float formatting, header percent-encoding

**Known JS limits** (excluded from samples, documented in the fixture):
whole-valued floats and -0.0 parse as ints in JavaScript; integers beyond
Number.MAX_SAFE_INTEGER lose precision.

**Note:** Token counting requires a real tokenizer (cl100k). The TypeScript engine computes payload sizes and character counts but token counts show "unavailable" until a browser-side tokenizer is integrated (out of scope per requirements).

## File Structure

```
web/
├── public/
│   ├── .nojekyll
│   └── data/
│       └── benchmark.json (copied from site/data/)
├── src/
│   ├── App.tsx
│   ├── main.tsx
│   ├── components/
│   │   └── Layout.tsx
│   ├── lib/
│   │   ├── engine.ts
│   │   ├── escape.ts
│   │   └── csvParser.ts
│   ├── pages/
│   │   ├── Home.tsx
│   │   ├── Playground.tsx
│   │   ├── Benchmarks.tsx
│   │   └── Docs.tsx
│   ├── styles/
│   │   └── index.css
│   └── workers/
│       └── encode.worker.ts
├── dist/ (built output)
├── package.json
├── tsconfig.json
├── vite.config.ts
└── tailwind.config.js
```

## Dependencies

**Runtime:**
- react ^19.3.1
- react-dom ^19.3.1
- monaco-editor ^0.58.0 (installed but not yet used - available for future Monaco editor integration)

**Build:**
- vite ^8.4.0
- @vitejs/plugin-react ^6.3.0
- tailwindcss ^4.3.5
- @tailwindcss/vite ^4.3.5
- typescript ~7.0.2

## What's Not Implemented (deliberate, see DELIVERABLES.md)

1. **Monaco editor integration** - Package installed but Playground uses a plain textarea
2. **Real tokenizer integration** - Token counts show "unavailable" (no cl100k in the browser;
   nothing is estimated)
3. **Browser automation** - `web/scripts/browser_test.py` now runs headless Chrome via CDP:
   12 screenshots at 390x844/834x1112/1440x900 in `web/screenshots/`, 0 console errors

## Next Steps for Production

1. Integrate Monaco editor for syntax-highlighted JSON/CSV editing
2. Add browser-side tokenizer (e.g., js-tiktoken with verified cl100k vocabulary)
3. Create compact SVG chart components for benchmark visualization
4. Run browser automation tests at 390x844, 834x1112, 1440x900 viewports
5. Add favicon and icons (placeholders exist from Vite scaffold)
6. Deploy to GitHub Pages at https://nikhilpatidar.github.io/entropy42/

## Commit Checklist

✅ Source code complete (12 TypeScript files)  
✅ Build succeeds (`npm run build` in 110ms)  
✅ Tests pass (9/9 in `tests/test_web_data.py`)  
✅ Benchmark data copied to `web/public/data/`  
✅ `.nojekyll` present in build output  
✅ GitHub Pages base path configured (`/entropy42/`)  
✅ TypeScript engine port verified against Python implementation  

**Build output committed:** `web/dist/` directory ready for GitHub Pages deployment.