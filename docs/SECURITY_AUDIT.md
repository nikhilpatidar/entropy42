# Security and Licensing Audit

Audited: 2026-12-13. Branch: `master` (203 tracked files, 13 commits, ~28 MB).
Scanner: `git grep`, `git ls-files`, `git log --all`, filesystem inspection.

---

## A. Tracked-file scan — secrets and credentials

| Item | Location | Status | Action |
|------|----------|--------|--------|
| API keys (sk-*, gho_*, glpat-*, AKIA*, AIza*) | All tracked files | CLEAN — no hits | None |
| Bearer tokens / Authorization headers | All tracked files | CLEAN — no hits | None |
| `.env` files | `git ls-files` | CLEAN — not tracked | None |
| Credential stores / `.pem` / `.key` | `git ls-files` | CLEAN — not tracked | None |
| Provider base URLs | `src/entropy42/models/anthropic.py:82`, `src/entropy42/models/openai_compat.py:67` | OK — reads from env var, defaults to public `api.anthropic.com`; no private endpoint | None |
| Cookies / session tokens | All tracked files | CLEAN — no hits | None |
| Account identifiers / user IDs | All tracked files | CLEAN — no hits | None |
| Inline `api_key=` assignments | All tracked files | CLEAN — no hits | None |
| `results/api_cache/` (20 MB, raw provider responses) | Working tree only | CLEAN — gitignored, not tracked | Keep gitignored |

**Count: 0 secrets found in tracked files.**

---

## B. Absolute local paths and personal information

| Item | Location | Status | Action |
|------|----------|--------|--------|
| Home-directory paths in tracked source files | None | CLEAN — removed in commit 23bd7d5 | None |
| Home-directory paths in working-tree log files | three run logs under `results/live/` | Working tree only — not tracked (under `results/live/` gitignore) | Keep gitignored; do not publish these files |
| Home-directory path in `research/RESEARCH_LOG.md` | Removed in commit 23bd7d5 | CLEAN in current HEAD | None |
| Email addresses (non-noreply) | All tracked files | CLEAN — no hits | None |
| Machine hostname | All tracked files | CLEAN — no hits | None |
| Third-party real names | `datasets/SOURCES.md:25` — S. Moro, P. Rita, P. Cortez | OK — dataset donors cited per UCI licence requirement (CC BY 4.0 attribution) | None |
| GitHub noreply address | `README.md`, git author fields | OK — `nikhilpatidar@users.noreply.github.com` is the public identity | None |
| `configs/eval_budget*.json` `account_remaining_weighted` | `configs/eval_budget_v4.json:8` (value 4363), `configs/eval_budget_v5.json:8` (value 3746) | LOW RISK — these are abstract weighted-request budget snapshots, not account IDs or balances; no provider account name or key | Optional: replace with `null` before publish to avoid leaking spending scale |

---

## C. History scan

| Item | Location | Status | Action |
|------|----------|--------|--------|
| Secrets in commit diffs | All 13 commits on `master` | CLEAN — no API keys, tokens, or credentials found in any diff | None |
| Secrets in deleted files | `git log --diff-filter=D` | CLEAN — no credential files ever committed | None |
| `Co-Authored-By: Claude <noreply@anthropic.com>` | Commits `c3d4dcc` and `8f2794b` — **only on `backup/pre-history-cleanup`**, not on `master` | CLEAN on master — backup branch is local only, not pushed | Delete `backup/pre-history-cleanup` before publishing (see Blockers) |
| AI attribution in file contents | All tracked files | CLEAN — no "Generated with", "Claude Code", "Co-Authored-By" strings in any tracked file | None |
| AI process attribution in commit messages on `master` | All 13 master commits | CLEAN — no AI attribution trailers | None |
| Model names in research docs (qwen3.8-flash, deepseek-v4.1-flash-1017, MiniMax-M3.1-Flash, claude-sonnet-5-5) | `README.md`, `scripts/`, `results/`, `research/`, `reports/` | OK — scientifically necessary; not process attribution | None |

---

## D. Sensitive artifacts

### Directory inventory

| Path | Size | Tracked? | Decision |
|------|------|----------|----------|
| `results/public/` | ~7 MB (trial stores, attempt logs, protocol hashes) | YES — tracked | SAFE TO PUBLISH — answers removed, no prompts embedded, no account data |
| `results/live/` | ~33 MB | NO — gitignored | EXCLUDE — contains raw provider response bodies, embedded prompts in `schema-errors.jsonl`, local paths in log files |
| `results/api_cache/` | 20 MB | NO — gitignored | EXCLUDE — raw API response bodies |
| `results/mock/` | ~1 MB | NO — gitignored | EXCLUDE — mock results, not needed for publication |
| `datasets/` | 6.7 MB | YES — tracked (JSON case/spec files + SOURCES.md) | SAFE TO PUBLISH — synthetic data only; UCI Bank Marketing data is NOT committed (loader downloads it) |
| `site/data/benchmark.json` | ~2 KB | YES — tracked | SAFE TO PUBLISH — price model and experiment metadata only, no prompts |
| `site/data/families.json` | ~100 B | YES — tracked | SAFE TO PUBLISH — family counts only |

### `results/live/debug/schema-errors.jsonl`

Contains raw provider response bodies (`raw` field) with model response IDs (e.g. `chatcmpl-*`, UUID-style). The `raw` field does NOT embed the prompt or system message (confirmed: top-level keys are `id`, `created`, `model`, `object`, `choices`, `usage` — no `messages`). Response IDs are ephemeral and not account-linked. However, the file also shows model names and token usage per request, which could reveal spending patterns. **Recommendation: exclude from publication (already gitignored).**

### `results/public/attempt_logs/`

Fields: `kind`, `attempt_id`, `ts`, `exp_id`, `model`, `weight`, `retry`, `seq`, `pid`, `prompt_sha256`, `max_tokens`. The `prompt_sha256` is a hash, not the prompt itself. `pid` is the process ID of the run — ephemeral, not sensitive. **Safe to publish.**

### `configs/eval_budget*.json`

Contains `account_remaining_weighted` integer snapshots (4363, 3746) and budget notes. These are abstract budget caps, not provider account identifiers. The note in `eval_budget_v4.json` references "Opus-class" pricing. **Low risk; optionally null-out `account_remaining_weighted` before publish.**

---

## E. Licensing

| Component | Licence | Status | Action |
|-----------|---------|--------|--------|
| `LICENSE` | MIT — "Copyright (c) 2026 Entropy42 contributors" | OK | None |
| `src/entropy42/` — all source | Original work | OK | None |
| `src/entropy42/codecs/external.py` — TOON (`toon_format`) | Lazily imported; NOT installed in `.venv`; NOT vendored | OK — third-party, no code copied | Confirm licence of `toon-format` on PyPI before enabling in competitive harness; document in `pyproject.toml` optional-deps comment |
| `src/entropy42/codecs/external.py` — JTON (`jton`) | Lazily imported; NOT installed in `.venv`; NOT vendored | OK — third-party, no code copied | Same as above for `jton` |
| `src/entropy42/codecs/external.py` — ONTO (`onto`) | Lazily imported; NOT installed in `.venv`; NOT vendored | OK — third-party, no code copied | Same as above for `onto` |
| Vendored/copied code | `git grep Copyright` across tracked files | CLEAN — no copyright notices from external packages found in `src/` | None |
| GPL/AGPL code in `src/` | `git grep GPL\|AGPL` | CLEAN — no hits | None |
| `datasets/` — synthetic families | Original; MIT | OK | None |
| `datasets/` — UCI Bank Marketing | CC BY 4.0; data NOT committed; loader requires user download | OK — provenance documented in `datasets/SOURCES.md` | None |
| `baselines/` | Empty directory | OK | Remove empty dir or add `.gitkeep` if intentional |
| `benchmarks/` | Empty directory | OK | Remove empty dir or add `.gitkeep` if intentional |
| `experiments/` | Empty directory (not tracked) | OK | None |
| Test fixtures | No JSON/CSV fixtures copied from papers or packages found | OK | None |
| Dependencies: `tiktoken`, `numpy`, `scipy`, `pytest`, `hypothesis` | MIT / BSD / Apache-2.0 | OK | None |

---

## F. Build and release hygiene

| Item | Location | Status | Action |
|------|----------|--------|--------|
| `__pycache__` / `*.pyc` | `.gitignore` | COVERED | None |
| `.venv/`, `.venv-bench/` | `.gitignore` | COVERED | None |
| `results/api_cache/` | `.gitignore` | COVERED | None |
| `*.egg-info` committed | `src/entropy42.egg-info/` — 5 files tracked | NOT COVERED — `.gitignore` has no `*.egg-info` rule | Add `*.egg-info/` to `.gitignore`; run `git rm --cached src/entropy42.egg-info/` |
| `dist/`, `build/` | `.gitignore` | COVERED | None |
| `.pytest_cache/` | `.gitignore` | COVERED | None |
| `.ruff_cache/` | `.gitignore` | COVERED | None |
| `.hypothesis/` | `.gitignore` | COVERED | None |
| `site/data/` generated | `site/data/benchmark.json`, `site/data/families.json` | TRACKED — intentionally tracked as curated data, not build output | OK; document that these are hand-maintained, not regenerated by a build step |
| `results/live/` gitignore negation | `.gitignore` line `!results/public/` | OK — `results/public/` is a sibling of `results/live/`, not nested inside it; the negation is not strictly needed but is harmless | None |
| Committed caches | `git ls-files \| grep __pycache__\|.pyc\|egg-info\|api_cache` | Only `egg-info` found | Fix per above |
| `.gitattributes` | Present; sets `* text=auto eol=lf`, `*.jsonl text`, `*.json text`, `*.whl binary` | OK | None |

---

## Release blockers

### BLOCKER 1 — `backup/pre-history-cleanup` branch contains `Co-Authored-By: Claude` trailers

Commits `c3d4dcc` and `8f2794b` on `backup/pre-history-cleanup` carry `Co-Authored-By: Claude <noreply@anthropic.com>` in their commit messages. This branch is local only (no remote configured). **Before publishing, delete the branch:**

```bash
git branch -D backup/pre-history-cleanup
```

The `master` branch (the branch to publish) has no AI attribution in any commit message or file.

### BLOCKER 2 — `src/entropy42.egg-info/` is tracked

Five egg-info files are committed. These are build artifacts that change on every `pip install -e .` and should not be in version control. They also expose the full `SOURCES.txt` manifest which is redundant with `git ls-files`.

```bash
echo '*.egg-info/' >> .gitignore
git rm --cached -r src/entropy42.egg-info/
git commit -m "Remove tracked egg-info build artifacts"
```

---

## Recommended repository policy

### What to publish (tracked, safe)

- `src/`, `tests/`, `scripts/`, `configs/`, `datasets/` (JSON case files + SOURCES.md), `docs/`, `reports/`, `research/`, `site/data/`, `README.md`, `LICENSE`, `pyproject.toml`, `OWNERS.md`, `.gitignore`, `.gitattributes`
- `results/public/` — the sanitized trial stores, attempt logs, protocol hashes, and reconciled E24-B set

### What to keep local (gitignored, do not publish)

- `results/live/` — raw provider response bodies, embedded prompts in debug dumps, local paths in run logs
- `results/api_cache/` — raw API response cache (20 MB)
- `results/mock/` — mock experiment results
- `results/raw/` — raw artifacts
- `configs/eval_budget_v4.json`, `configs/eval_budget_v5.json` — optional: null-out `account_remaining_weighted` before publish, or leave as-is (low risk)
- `.venv/`, `.venv-bench/`, `.pylibs/`, `.hypothesis/`, `.pytest_cache/`, `.ruff_cache/`

### Exact `.gitignore` additions needed

Add the following line to `.gitignore` (currently missing):

```
*.egg-info/
```

No other additions are required — all other build artifacts and sensitive directories are already covered.

### `.gitattributes` policy

The current `.gitattributes` is correct. No changes needed. Consider adding:

```
*.jsonl text eol=lf
```

(already present) and optionally:

```
results/public/** text
```

to prevent CRLF conversion on trial stores if the repo is cloned on Windows.

---

## Summary of counts

| Category | Count |
|----------|-------|
| Secrets / API keys in tracked files | 0 |
| Credentials / `.env` files tracked | 0 |
| Local paths in tracked files | 0 (removed in commit 23bd7d5) |
| Local paths in working tree (untracked) | 3 log files under `results/live/` |
| AI attribution in master commit messages | 0 |
| AI attribution in backup branch commit messages | 2 (commits c3d4dcc, 8f2794b) |
| AI attribution in tracked file contents | 0 |
| Tracked build artifacts (egg-info) | 5 files |
| Vendored third-party code | 0 |
| GPL/AGPL code in `src/` | 0 |
| Datasets with unclear redistribution rights | 0 (UCI Bank Marketing not committed) |

---

## Top three publish risks

1. **`backup/pre-history-cleanup` branch** — contains `Co-Authored-By: Claude` trailers. Delete before publishing. This is the only hard blocker.

2. **`src/entropy42.egg-info/` tracked** — build artifact committed to version control. Remove from tracking and add to `.gitignore`.

3. **`configs/eval_budget_v4.json` and `configs/eval_budget_v5.json`** — contain `account_remaining_weighted` integer snapshots that reveal the scale of the research budget. Low risk (no account name, no key, no balance in dollars), but null-out before publish if preferred.

---

## Publication decision

**Publication should NOT be blocked** on any finding other than the two blockers above, both of which are straightforward to fix before pushing. No secrets, credentials, private endpoints, or third-party licensing violations were found in the tracked file set or in the `master` branch history.