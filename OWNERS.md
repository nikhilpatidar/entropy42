# Release work: file ownership

Only the coordinator touches this file. Agents must not modify files outside their allocation
and must not create files in another agent's directory.

## Shared foundation (final; do not modify)
- `src/entropy42/prompt.py`, `src/entropy42/evaluators/comprehension.py` (imports the shared
  prompt), `scripts/export_benchmark.py`, `site/data/benchmark.json`,
  `site/data/families.json`.

## SDK + CLI agent
- `src/entropy42/optimize.py`, `src/entropy42/__init__.py` (only these exports may change),
  `src/entropy42/registry.py`, `src/entropy42/cli.py`, `src/entropy42/errors.py`
- `tests/test_sdk.py`, `tests/test_cli.py`
- `pyproject.toml` (console-script entry and packaging only; coordinate the rest with the
  coordinator)

## Website agent
- `site/**` (everything except `site/data/benchmark.json` and `site/data/families.json`)
- `tests/test_site_data.py`

## Documentation agent
- `README.md`, `docs/**` (except `docs/AUDIT.md`, `docs/SECURITY_AUDIT.md`),
  `examples/**`, `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, `CITATION.cff`
  (CITATION without AI-assistant references), `.github/ISSUE_TEMPLATE/**`,
  `.github/pull_request_template.md`

## Audit agents
- `docs/AUDIT.md` (research), `docs/SECURITY_AUDIT.md` (security/licensing)

## Coordinator only
- `.github/workflows/**`, `LICENSE`, `.gitignore`, `OWNERS.md`, `results/` (sanitisation),
  `.gitattributes`, release scripts, `entropy42.pub`/publishing.

Rules for everyone:
1. No AI-assistant attribution, co-author trailers or process notes anywhere.
2. No absolute local paths or machine-specific directories in tracked files you write.
3. No credentials, tokens or provider configuration.
4. Do not run live API calls or experiment writers.
5. Keep every new file ASCII-safe UTF-8 and targeted at Python 3.11+.
