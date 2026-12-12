"""Probe competitor behaviour on non-tabular / awkward inputs.

Documents unsupported cases honestly: nested JSON, empty strings, strings that look like
numbers, pipes/carets/newlines, unicode, mixed types, single-row, empty table.
"""
import json

import onto
import toon_format
import jton

CASES = {
    "empty_list": [],
    "one_row": [{"a": 1, "b": "x"}],
    "empty_string": [{"a": "", "b": 1}],
    "string_looks_numeric": [{"a": "123", "b": "1.5", "c": "true"}],
    "pipe_caret": [{"a": "x|y", "b": "p^q", "c": "`tick`"}],
    "newline": [{"a": "line1\nline2", "b": 2}],
    "unicode": [{"name": "Zoë", "city": "北京", "x": 1}],
    "none_hole": [{"a": None, "b": 1}, {"a": 2, "b": None}],
    "nested": [{"id": 1, "meta": {"x": 1, "y": 2}}, {"id": 2, "meta": {"x": 3, "y": 4}}],
    "array_col": [{"id": 1, "tags": ["a", "b"]}, {"id": 2, "tags": ["c"]}],
    "float_precision": [{"a": 0.1 + 0.2, "b": 1e-07, "c": 1e20}],
    "key_with_pipe": [{"a|b": 1, "c": 2}],
}

FORMATS = {
    "toon": (toon_format.dumps, toon_format.loads),
    "jton": (jton.dumps, jton.loads),
    "onto": (lambda d: onto.dumps(d, entity_name="T"), onto.loads),
}


def equal(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if type(a) is not type(b):
        return False
    if isinstance(a, list):
        return len(a) == len(b) and all(equal(x, y) for x, y in zip(a, b))
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k]) for k in a)
    return a == b


for case, doc in CASES.items():
    for fmt, (enc, dec) in FORMATS.items():
        try:
            s = enc(doc)
        except Exception as exc:  # noqa: BLE001
            print(f"{case:22s} {fmt:5s} REFUSED-ENCODE {type(exc).__name__}: {str(exc)[:90]}")
            continue
        try:
            back = dec(s)
        except Exception as exc:  # noqa: BLE001
            print(f"{case:22s} {fmt:5s} REFUSED-DECODE {type(exc).__name__}: {str(exc)[:90]}")
            continue
        ok = equal(doc, back)
        print(f"{case:22s} {fmt:5s} {'OK' if ok else 'MISMATCH'}"
              + ("" if ok else f"  in={json.dumps(doc)[:70]} out={json.dumps(back)[:70]}"))
