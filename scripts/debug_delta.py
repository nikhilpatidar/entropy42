import sys
sys.path.insert(0, "src")
from entropy42.codecs.cic import CIC
from entropy42.datasets.synthetic import users_defaults
from entropy42.tokenizers import get_counter

c = get_counter("cl100k")
doc = users_defaults(n=12, n_exc=1, seed=77).doc
vals = [r["id"] for r in doc]
print("vals:", vals)
print("delta:", CIC(counter=c)._encode_mode("delta", vals, {}))
print("seq:", CIC(counter=c)._encode_mode("seq", vals, {}))
print("dadelta5:", CIC(counter=c)._encode_mode("dadelta5", vals, {}))
