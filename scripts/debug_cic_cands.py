import sys
sys.path.insert(0, "src")
from entropy42.codecs.cic import CIC
from entropy42.datasets.synthetic import users_defaults
from entropy42.tokenizers import get_counter

c = get_counter("cl100k")
doc = users_defaults(n=1000, n_exc=15, seed=77).doc
vals = [r["id"] for r in doc]
for allowed in [None, ("raw", "const", "dict", "rle", "delta", "dadelta5", "dadelta10"),
                ("raw", "delta")]:
    cic = CIC(counter=c, allowed=allowed)
    print("allowed:", allowed)
    print("  candidates:", list(cic._candidates("id", vals, {}).keys()))
    print("  delta body first 60:", (cic._encode_mode("delta", vals, {}) or "NONE")[:60])
