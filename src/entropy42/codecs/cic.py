"""CIC — Compositional Information Codec.

A lossless, column-oriented table codec that chooses a reversible transformation per column
and prices every choice with a real tokenizer against the whole serialized payload.

Grammar (one line per column; all fields are escaped for their delimiter)::

    @cic n=5 shared=0
    id:int delta 1 2 1 2 1
    status:str dict ok,fail 1 2 1 1 2
    name:str raw alice bob carol dave eve
    score:float const 42.5
    note:str rle 3@x 2@y

Modes (each must reconstruct exactly `n` values):

    raw <v...>              n escaped values
    const <v>               one value repeated n times
    dict <k...>#<i...>      dictionary then n indices (1-based)
    delta <d...>            first absolute, rest differences (ints only)
    dadelta<k> <d...>       anchored delta: every k-th row absolute (ints only)
    seq <a>,<step>          arithmetic sequence (ints only)
    rle <count>@<v> ...     run-length, counts sum to n
    deflt <d> <i>=<v> ...   default with exceptions at 1-based positions

Unsupported inputs are rejected (`ValueError`), never coerced. Decoding validates counts and
fails explicitly on malformed input; no unbounded allocation is possible because every mode
must produce exactly `n` values and counts are checked before expansion.

Selection: greedy per column, then an optional 1-opt local search, both measured on the
complete payload (tokenization is not additive across boundaries).
"""

from __future__ import annotations

from collections import Counter
from typing import Any
from urllib.parse import quote, unquote

from entropy42.codecs.base import Codec, EncodeResult, Fidelity
from entropy42.codecs.tabular import (
    column_type,
    escape,
    fmt_scalar,
    is_flat_table,
    parse_scalar,
    split_row,
)
from entropy42.tokenizers import get_counter

NL = "\n"
SP = " "
MODES_CORE = ("raw", "const", "dict", "rle", "deflt")

MAX_N = 200_000  # refuse absurd tables rather than allocate unbounded structures
SAFE = "~_.-"  # characters left unescaped by percent-encoding

CIC_LEGEND = (
    "CIC table format. Line 1 `@cic n=N` gives the row count. Each following line encodes "
    "ONE column: `name:type mode body`. Columns are independent and align by row index: the "
    "i-th value of every column belongs to the i-th row (1-based). Types are int, float, "
    "str, bool, null.\n"
    "Values are percent-encoded with a leading marker: a value is `~` followed by the "
    "percent-encoded text (so `~` itself is %7E, a space is %20, an empty string is `~`). "
    "Dictionary words are written literally with commas separating them.\n"
    "Modes (each reconstructs exactly N values):\n"
    "- raw v1 v2 ... : N values in row order (values may be quoted if they contain spaces).\n"
    "- const v : the same value in all N rows.\n"
    "- dict w1,w2,...#i1 i2 ... : a dictionary of words, then N 1-based dictionary indices.\n"
    "- rle count@value ... : runs in row order; counts sum to N.\n"
    "- deflt d p=v ... : d in every row except 1-based positions p that hold v.\n"
    "- seq start,step : arithmetic series; row i holds start+(i-1)*step.\n"
    "- delta first d2 d3 ... : row 1 absolute, each later row is the previous row plus the "
    "listed difference.\n"
    "- dadeltaK first d2 ... : like delta, but every K-th row (rows 1, K+1, 2K+1, ...) is "
    "absolute and the rows in between are differences from the previous row."
)


def _q(v: Any) -> str:
    """Percent-encode a scalar with an explicit marker so "" is distinguishable."""
    return "~" + quote(fmt_scalar(v), safe=SAFE)


def _plain(v: Any) -> str:
    """Dictionary word shown literally for readability; commas are percent-encoded only."""
    return quote(fmt_scalar(v), safe=SAFE + " ,")


def _unq(s: str, plain: bool) -> str:
    """Decode a value or dictionary word. `plain` words carry no `~` marker."""
    if plain:
        return unquote(s)
    if not s.startswith("~"):
        raise ValueError(f"missing value marker in {s!r}")
    return unquote(s[1:])


class CIC(Codec):
    name = "cic"
    fidelity = Fidelity.LOSSLESS

    def __init__(
        self,
        counter: Any = None,
        shared_dicts: bool = True,
        local_search: bool = True,
        int_modes: bool = True,
        allowed: tuple[str, ...] | None = None,
        plain_dicts: bool = False,
    ) -> None:
        # `allowed` restricts the mode set, which gives a fair "conventional column-wise"
        # baseline (raw/dict/rle/delta only) to compare the rule modes against.
        self.allowed = allowed
        self.counter = counter or get_counter("cl100k")
        self.shared_dicts = shared_dicts
        self.local_search = local_search
        self.int_modes = int_modes
        # plain_dicts: emit dictionary words literally (readable) instead of
        # percent-encoded; removes no information and is verified by round-trip.
        self.plain_dicts = plain_dicts
        self.name = (
            "cic"
            if (shared_dicts and local_search)
            else ("cic_noshared" if not shared_dicts else "cic_nosearch")
        )

    # ------------------------------------------------------------------ cost
    def _cost(self, payload: str) -> int:
        return self.counter.count(payload)

    # ------------------------------------------------------------------ modes
    @staticmethod
    def _values(doc: list[dict], col: str) -> list[Any]:
        return [r[col] for r in doc]

    def _encode_mode(self, mode: str, vals: list[Any], dicts: dict[str, list[str]]) -> str | None:
        n = len(vals)
        if mode == "raw":
            return "raw " + SP.join(escape(fmt_scalar(v), SP) for v in vals)
        if mode == "const":
            if not vals:
                return None
            if len({(type(v).__name__, v) for v in vals}) != 1:
                return None
            return "const " + _q(vals[0])
        if mode == "dict":
            texts = [fmt_scalar(v) for v in vals]
            key = "\x00".join(sorted(set(texts)))
            if key in dicts:
                words = dicts[key]
            else:
                words = [
                    w
                    for w, _ in Counter(texts).most_common()
                    if len(w) <= 24 and texts.count(w) >= 2
                ]
                dicts[key] = words
            if not words:
                return None
            idx = {w: i + 1 for i, w in enumerate(words)}
            if any(t not in idx for t in texts):
                return None
            if len(words) >= n:
                return None  # dictionary cannot pay when every value is unique
            return (
                "dict "
                + ",".join(_plain(w) if self.plain_dicts else _q(w) for w in words)
                + "#"
                + SP.join(str(idx[t]) for t in texts)
            )
        if mode == "rle":
            runs: list[tuple[int, str]] = []
            for v in vals:
                t = fmt_scalar(v)
                if runs and runs[-1][1] == t:
                    runs[-1] = (runs[-1][0] + 1, t)
                else:
                    runs.append((1, t))
            if len(runs) >= len(vals) * 0.7:
                return None
            return "rle " + SP.join(f"{c}@{_q(t)}" for c, t in runs)
        if mode == "deflt":
            if not vals:
                return None
            top = Counter((type(v).__name__, v) for v in vals).most_common(1)[0]
            default = top[0][1]
            freq = top[1]
            if freq / n < 0.5:
                return None
            exc = [
                (i + 1, v)
                for i, v in enumerate(vals)
                if (type(v).__name__, v) != (type(default).__name__, default)
            ]
            return ("deflt " + _q(default) + " " + SP.join(f"{i}={_q(v)}" for i, v in exc)).strip()
        if mode in ("delta", "seq") or mode.startswith("dadelta"):
            if not self.int_modes:
                return None
            ints = [v for v in vals]
            if not all(isinstance(v, int) and not isinstance(v, bool) for v in ints) or not vals:
                return None
            if mode == "seq":
                if n == 1:
                    return f"seq {ints[0]},0"
                step = ints[1] - ints[0]
                if all(b - a == step for a, b in zip(ints, ints[1:])):
                    return f"seq {ints[0]},{step}"
                return None
            k = None
            if mode.startswith("dadelta"):
                k = int(mode[len("dadelta") :]) if mode[len("dadelta") :] else None
                if k is None or k < 2:
                    return None
            prev: int | None = None
            out: list[str] = []
            for i, v in enumerate(ints):
                anchor = False if k is None else (i % k == 0)
                if prev is None or anchor:
                    out.append(str(v))
                else:
                    d = v - prev
                    if abs(d) > 10_000_000:
                        return None
                    out.append(str(d))
                prev = v
            head = "delta" if k is None else f"dadelta{k}"
            return head + " " + SP.join(out)
        return None

    def _decode_mode(
        self, col: str, mode: str, body: str, n: int, types: dict[str, str]
    ) -> list[Any]:
        if mode == "raw":
            vals = split_row(body, SP) if body else []
            if len(vals) != n:
                raise ValueError(f"{col}: raw expects {n} values, got {len(vals)}")
            return [parse_scalar(v, types[col]) for v in vals]
        if mode == "const":
            if n > MAX_N:
                raise ValueError("table too large")
            return [parse_scalar(_unq(body, False), types[col])] * n
        if mode == "dict":
            words_s, _, idx_s = body.partition("#")
            words = split_row(words_s, ",") if words_s else []
            idxs = split_row(idx_s, SP) if idx_s else []
            if len(idxs) != n:
                raise ValueError(f"{col}: dict expects {n} indices, got {len(idxs)}")
            out = []
            for i in idxs:
                k = int(i)
                if k < 1 or k > len(words):
                    raise ValueError(f"{col}: dictionary index {k} out of range")
                out.append(parse_scalar(_unq(words[k - 1], self.plain_dicts), types[col]))
            return out
        if mode == "rle":
            parts = split_row(body, SP) if body else []
            out = []
            total = 0
            for p in parts:
                cnt_s, _, val = p.partition("@")
                cnt = int(cnt_s)
                if cnt < 0 or total + cnt > n:
                    raise ValueError(f"{col}: run overflow at {p!r}")
                total += cnt
                out.extend([parse_scalar(_unq(val, False), types[col])] * cnt)
            if total != n:
                raise ValueError(f"{col}: runs cover {total} of {n} rows")
            return out
        if mode == "deflt":
            first, _, rest = body.partition(SP)
            default = parse_scalar(_unq(first, False), types[col])
            seq = [default] * n
            for entry in split_row(rest, SP) if rest else []:
                i_s, _, v = entry.partition("=")
                i = int(i_s)
                if i < 1 or i > n:
                    raise ValueError(f"{col}: exception at row {i} out of range")
                seq[i - 1] = parse_scalar(_unq(v, False), types[col])
            return seq
        if mode in ("delta", "seq") or mode.startswith("dadelta"):
            if types[col] != "int":
                raise ValueError(f"{col}: delta/seq require int, got {types[col]}")
            parts = split_row(body, SP) if body else []
            if mode == "seq":
                if len(parts) != 1:
                    raise ValueError(f"{col}: seq expects one pair")
                a_s, _, step_s = parts[0].partition(",")
                a, step = int(a_s), int(step_s)
                return [a + i * step for i in range(n)]
            if len(parts) != n:
                raise ValueError(f"{col}: delta expects {n} values, got {len(parts)}")
            k = None
            if mode.startswith("dadelta"):
                k = int(mode[len("dadelta") :])
            out: list[int] = []
            prev: int | None = None
            for i, p in enumerate(parts):
                v = int(p)
                anchor = False if k is None else (i % k == 0)
                v = v if (anchor or prev is None) else prev + v
                out.append(v)
                prev = v
            return out
        raise ValueError(f"{col}: unknown mode {mode!r}")

    # ------------------------------------------------------------------ build
    @staticmethod
    def _mode_line(col: str, typ: str, mode: str, body: str) -> str:
        return f"{col}:{typ} {mode} {body}".rstrip(" ")

    def _payload(
        self,
        doc: list[dict],
        cols: list[str],
        types: dict[str, str],
        chosen: dict[str, tuple[str, str]],
    ) -> str:
        head = f"@cic n={len(doc)}" + ("" if self.shared_dicts else " shared=0")
        lines = [head]
        for c in cols:
            mode, body = chosen[c]
            lines.append(self._mode_line(c, types[c], mode, body))
        return NL.join(lines)

    def _candidates(self, col: str, vals: list[Any], dicts: dict[str, list[str]]) -> dict[str, str]:
        out: dict[str, str] = {}
        modes = list(MODES_CORE)
        if self.int_modes:
            modes += ["delta", "seq", "dadelta5", "dadelta10"]
        if self.allowed is not None:
            modes = [m for m in modes if m.split(" ")[0] in self.allowed]
        for m in modes:
            body = self._encode_mode(m, vals, dicts)
            if body is not None:
                out[m.split(" ")[0]] = body.split(" ", 1)[1] if " " in body else ""
        return out

    def encode(self, doc: Any) -> EncodeResult:
        if not is_flat_table(doc):
            raise ValueError("CIC requires a flat table of scalars")
        n = len(doc)
        if n > MAX_N:
            raise ValueError(f"CIC refuses {n} rows (limit {MAX_N})")
        cols = list(doc[0].keys())
        types = {c: column_type([r[c] for r in doc]) for c in cols}
        if any(t == "mixed" for t in types.values()):
            raise ValueError("CIC refuses mixed-typed columns")
        dicts: dict[str, list[str]] = {}
        chosen: dict[str, tuple[str, str]] = {}
        # column 1: honest raw baseline
        for c in cols:
            vals = self._values(doc, c)
            body = self._encode_mode("raw", vals, dicts) or ""
            chosen[c] = ("raw", body.split(" ", 1)[1] if body.startswith("raw ") else "")
        best = self._payload(doc, cols, types, chosen)
        best_cost = self._cost(best)

        for c in cols:
            cands = self._candidates(c, self._values(doc, c), dicts)
            pick = ("raw", cands.get("raw", ""))
            pick_cost = None
            for mode, body in cands.items():
                chosen[c] = (mode, body)
                payload = self._payload(doc, cols, types, chosen)
                cost = self._cost(payload)
                if pick_cost is None or cost < pick_cost:
                    pick, pick_cost = (mode, body), cost
            chosen[c] = pick
            best = self._payload(doc, cols, types, chosen)
            best_cost = self._cost(best)

        if self.local_search:
            improved = True
            rounds = 0
            while improved and rounds < 3:
                improved, rounds = False, rounds + 1
                for c in cols:
                    cands = self._candidates(c, self._values(doc, c), dicts)
                    keep = chosen[c]
                    for mode, body in cands.items():
                        chosen[c] = (mode, body)
                        cost = self._cost(self._payload(doc, cols, types, chosen))
                        if cost < best_cost:
                            best_cost = cost
                            keep = (mode, body)
                            best = self._payload(doc, cols, types, chosen)
                            improved = True
                    chosen[c] = keep

        legend = CIC_LEGEND
        return EncodeResult(
            payload=best,
            legend=legend,
            meta={"n_rows": n, "modes": {c: chosen[c][0] for c in cols}, "tokens": best_cost},
        )

    # ------------------------------------------------------------------ decode
    def decode(self, payload: str) -> list[dict[str, Any]]:
        lines = payload.split(NL)
        head = lines[0]
        if not head.startswith("@cic "):
            raise ValueError("missing @cic header")
        n: int | None = None
        for part in head[5:].split(SP):
            if part.startswith("n="):
                n = int(part[2:])
        if n is None:
            raise ValueError("missing n=")
        if n < 0 or n > MAX_N:
            raise ValueError("row count out of supported range")
        cols: list[str] = []
        types: dict[str, str] = {}
        series: dict[str, list[Any]] = {}
        for line in lines[1:]:
            if not line:
                continue
            spec, _, body = line.partition(SP)
            if ":" not in spec:
                raise ValueError(f"bad column spec {spec!r}")
            c, _, t = spec.partition(":")
            if t not in {"str", "int", "float", "bool", "null"}:
                raise ValueError(f"unsupported type {t!r}")
            mode, _, rest = body.partition(SP) if SP in body else (body, "", "")
            vals = self._decode_mode(c, mode, rest, n, {c: t})
            if c in series:
                raise ValueError(f"duplicate column {c!r}")
            cols.append(c)
            types[c] = t
            series[c] = vals
        out: list[dict[str, Any]] = []
        for i in range(n):
            out.append({c: series[c][i] for c in cols})
        return out
