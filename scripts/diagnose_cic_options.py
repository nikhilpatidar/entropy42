"""Compare CIC under its different option combinations on representative columns.

Purpose: establish which knobs are no-ops and where they matter, before ablating in E17.
"""
import sys
sys.path.insert(0, "src")
from entropy42.codecs.cic import CIC
from entropy42.datasets.synthetic import FAMILIES
from entropy42.tokenizers import get_counter

c = get_counter("cl100k")
doc = FAMILIES["users_defaults"](n=1000, n_exc=15, seed=77).doc
vals = [r["id"] for r in doc]
ids = [r["id"] for r in doc]

configs = {
    "default": {},
    "int_modes=False": {"int_modes": False},
    "local_search=False": {"local_search": False},
    "shared_dicts=False": {"shared_dicts": False},
    "shared+nosearch": {"shared_dicts": False, "local_search": False},
}
for name, kw in configs.items():
    cic = CIC(counter=c, **kw)
    r = cic.encode(doc)
    print(f"{name:20s} tokens={r.meta['tokens']:5d} modes={r.meta['modes']}")

print("\nid column candidates (default):", [k for k in CIC(counter=c)._candidates("id", vals, {})])
for body in CIC(counter=c)._candidates("id", vals, {}).values():
    print(" ", body[:70])
