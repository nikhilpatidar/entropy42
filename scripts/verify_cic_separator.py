#!/usr/bin/env python
"""Targeted check: the dictionary '#' separator collision fix in CIC.

Runs adversarial values containing '#', '#1', 'a#b', percent-encoded lookalikes,
and dict-mode-heavy tables through encode/decode with both local_search settings.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.codecs.cic import CIC  # noqa: E402

vals = ["#", "#1", "a#b", "x y", "~", "%23", "ok#", "#ok", "", "3#5@", "k#v#w"]
doc = []
for i in range(40):
    doc.append({"id": i, "v": vals[i % len(vals)], "s": "p#" + ("q" if i % 3 else "r")})
for ls in (True, False):
    c = CIC(local_search=ls)
    r = c.encode(doc)
    back = c.decode(r.payload)
    assert back == doc, f"MISMATCH local_search={ls}"
    print(f"local_search={ls} tokens={r.meta['tokens']} modes={r.meta['modes']} ROUNDTRIP OK")
print("payload head:")
print(r.payload[:500])
