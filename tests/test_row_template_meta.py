"""RowTemplate metadata must describe the payload it wrote, not the last one tried."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from entropy42.codecs.candidates import RowTemplate
from entropy42.exact import strict_equal

STATUS = ["active", "suspended", "pending"]


def _tpl_lines(payload):
    return [ln for ln in payload.split("\n") if ln.startswith("TPL ")]




DOC = [
    {"a": STATUS[i % 3], "b": f"b{i % 5}", "c": f"c{(i // 3) % 4}"}
    for i in range(100)
]


def _shapes(*keys):
    return len({tuple(row[k] for k in keys) for row in DOC})


def test_n_templates_counts_the_winning_candidate():
    # 100 rows. Key sets are evaluated in order [a] [b] [c] [a,b] [b,c] [a,b,c];
    # [a,b] is cheapest with 15 row shapes, while the last candidate [a,b,c] has
    # 60 and is far too expensive to write.
    assert (_shapes("a", "b"), _shapes("a", "b", "c")) == (15, 60)
    result = RowTemplate().encode(DOC)
    emitted = _tpl_lines(result.payload)
    assert result.meta["template_keys"] == ["a", "b"]
    assert len(emitted) == 15
    assert result.meta["n_templates"] == len(emitted)
    # The count is the winner's, never the 60 of the last candidate evaluated.
    assert result.meta["n_templates"] != _shapes("a", "b", "c")
    assert strict_equal(RowTemplate(keys=["a", "b"]).decode(result.payload), DOC)


def test_n_templates_counts_for_an_explicit_key_set():
    # An explicit key set is a single candidate, so the count is its tuple count.
    doc = [{"a": "approved" if i % 2 else "rejected", "b": str(i)} for i in range(12)]
    result = RowTemplate(keys=["a"]).encode(doc)
    assert result.meta["template_keys"] == ["a"]
    assert result.meta["n_templates"] == len(_tpl_lines(result.payload)) == 2
    assert strict_equal(RowTemplate(keys=["a"]).decode(result.payload), doc)
