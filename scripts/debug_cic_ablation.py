import sys
sys.path.insert(0, "src")
from entropy42.codecs.cic import CIC
from entropy42.datasets.synthetic import users_defaults
from entropy42.tokenizers import get_counter

c = get_counter("cl100k")
doc = users_defaults(n=1000, n_exc=15, seed=77).doc
for name, kw in [
    ("default", {}),
    ("nosearch", {"local_search": False}),
    ("norules", {"allowed": ("raw", "const", "dict", "rle", "delta", "dadelta5", "dadelta10")}),
    ("core", {"allowed": ("raw", "dict", "rle")}),
]:
    r = CIC(counter=c, **kw).encode(doc)
    print(name, r.meta["tokens"], r.meta["modes"])
    print("  first 240 chars:", r.payload[:240].replace("\n", " | "))
