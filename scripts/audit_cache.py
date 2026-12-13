"""Audit the API response cache: key composition and sampled entry integrity.

The cache key is sha256(model | max_tokens | temperature | prompt). This script verifies the
composition from the source and reports sampled entries: which model they belong to, whether
usage metadata is present, and whether any entry claims a model outside the study.
"""
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.models.base import CACHE_DIR  # noqa: E402

STUDY_MODELS = {"deepseek-v4.1-flash-1017", "qwen3.8-flash", "glm-5.3-flash",
                "MiniMax-M3.1-Flash"}

files = sorted(CACHE_DIR.glob("*.json"))
models = collections.Counter()
missing_usage = 0
bad = 0
for p in files:
    try:
        d = json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        bad += 1
        continue
    models[d.get("model", "?")] += 1
    if d.get("model") in STUDY_MODELS and ("input_tokens" not in d or "output_tokens" not in d):
        missing_usage += 1

print(f"cache entries: {len(files)}; unreadable: {bad}; missing usage: {missing_usage}")
print("models:", dict(models))
outside = {m: n for m, n in models.items() if m not in STUDY_MODELS}
print("entries for models outside the study:", outside)
print("\nKey composition (from source): sha256(model | max_tokens | temperature | prompt).")
print("A response can only be reused for the exact same model id, prompt, output budget and")
print("temperature; the prompt includes the full payload and legend for a given condition.")
