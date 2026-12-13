# Release work: file ownership

Only the coordinator touches this file. Agents must not modify files outside their allocation
and must not create files in another agent's directory. Every agent runs tests with
`.venv/bin/python -m pytest` and lints with `.venv/bin/python -m ruff check src tests`.

## Agent 3 — algorithms (candidates)
- `src/entropy42/codecs/candidates.py` (new; registered separately from the public formats)
- `scripts/bench_candidates.py` (offline round-trip + token benchmark)
- `tests/test_candidates.py`
- Do NOT edit `src/entropy42/registry.py` or `optimize.py`; propose registration to the coordinator.

## Agent 4 — response-policy protocol
- `research/PROTOCOL_RESPONSE_POLICY.md`
- `src/entropy42/protocol/__init__.py`, `src/entropy42/protocol/prompts.py` (versioned templates)
- `scripts/build_response_policy_suite.py`, `scripts/run_response_policy.py`,
  `scripts/analyse_response_policy.py`
- `tests/test_protocol.py`
- Do NOT run live API calls unless the coordinator explicitly authorises; do not write to
  `results/live/` without a coordinator-provided exp-id.

## Agent 5 — website
- `web/**` (React/TS/Vite/Tailwind/Monaco app; `web/dist/` committed as the Pages artifact)
- `web/public/data/*` is generated; read `site/data/benchmark.json`, never edit it
- `tests/test_web_data.py`
- Do NOT edit `src/` or `site/`.

## Coordinator only
- `src/entropy42/optimize.py`, `registry.py`, `exact.py`, `codecs/tabular_v2.py`, `cli.py`
- `scripts/export_benchmark.py`, `scripts/sanitize_artifacts.py`, `results/public/`
- `README.md`, `docs/`, `.github/workflows/`, `.gitignore`, `LICENSE`, release scripts
  and every push/deploy action.

Rules for everyone: no assistant attribution; no absolute local paths; no credentials; no
live API calls; keep ASCII-safe UTF-8; Python target 3.11+, tests must stay green.
