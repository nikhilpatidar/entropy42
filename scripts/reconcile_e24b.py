"""Reconstruct the E24-B transmitted prompts and reconcile per-trial token records.

Why this exists
---------------
E24-B was run in two processes. During the run the suite builder was edited twice:

  1. the *legend* was, for a while, dropped from OFFU V2 payloads (then restored);
  2. ``prompt_tokens`` was changed from "payload text only" to "the full assembled prompt
     (payload + legend)". The runner recorded ``payload_tokens`` from this field, so the two
     processes recorded different quantities under the same name.

Neither edit changed the *documents* or the *questions*: every trial's question and expected
answer match the final suite exactly (asserted below). What changed is the reconstructed
prompt string for 8 OFFU V2 trials (legend dropped; 7 distinct cases) and the meaning of the
recorded ``payload_tokens`` for 106 trials (the second shim).

This script rebuilds, deterministically, the prompt each trial was sent (the attempt log
holds ``sha256(prompt)`` for every HTTP attempt) and reports:

  * how many trials reconstruct to an attempt (should be all but the cached ones),
  * which trials were served from the response cache (no attempt, no billed usage),
  * the prompt tokens each trial actually had under the variant that was transmitted,
  * a reconciled ``prompt_tokens_recon`` field for analysis.

It never modifies ``results/live/e24b-v1.trials.jsonl``. It writes
``results/e24b_reconciled.json`` (one record per trial) and prints the audit.
"""
from __future__ import annotations

import collections
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from entropy42.evaluators.comprehension import assemble_prompt  # noqa: E402
from entropy42.tokenizers import get_counter  # noqa: E402

COUNTER = get_counter("cl100k")


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def main() -> int:
    cases = {c["id"]: c for c in json.loads((ROOT / "datasets/e24b_cases.json").read_text())}
    trials = [json.loads(x) for x in
              (ROOT / "results/live/e24b-v1.trials.jsonl").read_text().splitlines() if x.strip()]
    att = [json.loads(x) for x in
           (ROOT / "results/live/attempts/e24b-v1.attempts.jsonl").read_text().splitlines()
           if x.strip()]
    attempts = [r for r in att if r["kind"] == "attempt"]
    attempted = collections.defaultdict(list)
    for a in attempts:
        attempted[a["prompt_sha256"]].append(a)

    # 1. Every trial's question and expected answer must match the final suite.
    qdiff = [r["trial_id"] for r in trials
             if r["question"] != cases[r["case"]]["question"]
             or str(r["expected"]) != str(cases[r["case"]]["answer"])]
    if qdiff:
        raise SystemExit(f"question/answer drift in {len(qdiff)} trials: {qdiff[:5]}")
    print(f"trials={len(trials)} question/answer drift=0 (final suite is the case set)")

    # 2. Reconstruct the transmitted prompt under the two legend variants that were actually
    #    live. Prefer the full-prompt variant; fall back to the no-legend variant only for
    #    OFFU V2, which is the one family whose legend was briefly stripped.
    #
    #    The recorded ``payload_tokens`` is *not* the transmitted prompt for every trial: the
    #    runner was changed mid-run (see ``reporting_regime`` below). Trials run before the
    #    change recorded the prompt without the fixed instruction suffix; trials after it
    #    recorded the full prompt. ``prompt_tokens_recon`` is the authoritative value; the
    #    difference ``prompt_tokens_recon - payload_tokens`` is 0 for the post-change trials
    #    and the instruction-suffix token count (59-64) for the pre-change ones.
    reconciled = []
    cache_hits = []
    variant_counts: collections.Counter = collections.Counter()
    regime_counts: collections.Counter = collections.Counter()
    for r in trials:
        c = cases[r["case"]]
        p = c["payloads"][r["condition"]]
        options = [("full", p["legend"])]
        if r["condition"] == "offu_v2" and p["legend"]:
            options.append(("no_legend", ""))
        hit = None
        for name, legend in options:
            prompt = assemble_prompt(p["text"], legend, c["question"])
            h = _sha(prompt)
            if h in attempted and any(a["model"] == r["model"] for a in attempted[h]):
                hit = (name, prompt, h)
                break
        if hit is None:
            # No attempt for this (model, prompt): a response-cache hit from the *other*
            # model's byte-identical prompt, or a genuinely unmatchable record.
            cross = [h for _, legend in options
                     for h in [_sha(assemble_prompt(p["text"], legend, c["question"]))]
                     if h in attempted]
            cache_hits.append({"trial_id": r["trial_id"], "cross_model": bool(cross),
                               "input_tokens": r.get("input_tokens"),
                               "output_tokens": r.get("output_tokens")})
            reconciled.append({**r, "prompt_variant": "cache_hit",
                               "prompt_tokens_recon": None})
            variant_counts["cache_hit"] += 1
            continue
        name, prompt, h = hit
        variant_counts[name] += 1
        recon = COUNTER.count(prompt)
        # The two recording regimes: recorded == recon (post-change) or recorded == recon
        # minus the instruction suffix (pre-change). Anything else is a defect to surface.
        if r["payload_tokens"] == recon:
            regime = "full_prompt"
        elif 0 < recon - r["payload_tokens"] <= 128:
            regime = "payload_plus_legend"
        else:
            regime = "UNEXPLAINED"
        regime_counts[regime] += 1
        reconciled.append({**r, "prompt_variant": name,
                           "prompt_tokens_recon": recon, "reporting_regime": regime})

    print(f"prompt variants: {dict(variant_counts)}")
    print(f"recording regimes: {dict(regime_counts)}")
    if regime_counts["UNEXPLAINED"]:
        print("  Unexplained records (recorded payload_tokens neither own prompt nor its "
              "legend-only shim):", [x["trial_id"] for x in reconciled
                                      if x.get("reporting_regime") == "UNEXPLAINED"])
    print(f"cache-served trials (no HTTP attempt): {len(cache_hits)}")
    for ch in cache_hits:
        print(f"  {ch['trial_id']}  cross-model={ch['cross_model']}  "
              f"recorded in={ch['input_tokens']} out={ch['output_tokens']}")

    # 3. Reconcile recorded payload_tokens against reconstructed prompt tokens.
    diff = [x for x in reconciled if x["prompt_tokens_recon"] is not None
            and x["payload_tokens"] != x["prompt_tokens_recon"]]
    print(f"recorded payload_tokens differ from reconstructed prompt tokens: {len(diff)}")
    for x in diff[:8]:
        print(f"  {x['trial_id']}: recorded {x['payload_tokens']} vs recon "
              f"{x['prompt_tokens_recon']} ({x['prompt_variant']})")

    out = ROOT / "results" / "e24b_reconciled.json"
    out.write_text(json.dumps({
        "question_drift": 0,
        "prompt_variants": dict(variant_counts),
        "recording_regimes": dict(regime_counts),
        "cache_hits": cache_hits,
        "payload_token_mismatch": len(diff),
        "trials": reconciled,
    }, indent=1), encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
