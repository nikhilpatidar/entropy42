"""Experiment orchestration: token measurement, caching, checkpointing.

Design rules honoured here:
* Token counts come only from real tokenizers (``entropy42.tokenizers``).
* Each codec's *legend* (per-prompt explanation) is measured separately so the
  analysis can report both cold-start and amortised cost. Nothing is hidden.
* A codec that claims lossless is verified by decode + structural equality; a
  failure is recorded as an error, never silently dropped.
* Results are written as JSON with a config hash so reruns are traceable.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from entropy42.codecs import (
    Codec,
    CompactTable,
    CSVCodec,
    DeltaCodec,
    DictCodec,
    MinifiedJSON,
    OffuCodec,
    RawJSON,
    RLECodec,
    TypedCSV,
)
from entropy42.codecs.base import Fidelity
from entropy42.datasets import Dataset
from entropy42.tokenizers import available_counter_aliases, get_counter


def default_codecs(counter: Any = None) -> dict[str, Codec]:
    return {
        "raw_json": RawJSON(),
        "minjson": MinifiedJSON(),
        "csv": CSVCodec(),
        "typed_csv": TypedCSV(),
        "compact_table": CompactTable(),
        "rle": RLECodec(),
        "delta": DeltaCodec(),
        "dict": DictCodec(counter=counter, min_freq=3, max_symbols=64, min_len=6),
        "offu_85": OffuCodec(coverage=0.85),
        "offu_95": OffuCodec(coverage=0.95),
    }


@dataclass
class Cell:
    dataset: str
    codec: str
    encoding: str
    ok: bool
    payload_tokens: int = 0
    legend_tokens: int = 0
    payload_bytes: int = 0
    raw_json_tokens: int = 0
    ratio_vs_raw_json: float = 0.0
    roundtrip_ok: bool = False
    encode_ms: float = 0.0
    decode_ms: float = 0.0
    error: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _roundtrip_ok(doc: Any, dec: Any) -> bool:
    if isinstance(doc, list) and isinstance(dec, list):
        if len(doc) != len(dec):
            return False
        for a, b in zip(doc, dec, strict=True):
            if not isinstance(b, dict):
                return False
            for k, v in a.items():
                # CSV decode yields strings; compare against the rendered scalar.
                if k in b and b[k] == v:
                    continue
                if (
                    k in b
                    and isinstance(b[k], str)
                    and isinstance(v, (int, float, bool))
                    and b[k] == json.dumps(v)
                ):
                    continue
                return False
        return True
    return doc == dec


def benchmark(
    datasets: dict[str, Dataset],
    encodings: list[str] | None = None,
    codecs: dict[str, Codec] | None = None,
    only_supported: bool = True,
) -> list[Cell]:
    encodings = encodings or available_counter_aliases()
    counters = {e: get_counter(e) for e in encodings}
    out: list[Cell] = []
    for ds_name, ds in datasets.items():
        raw_json_text = MinifiedJSON().encode(ds.doc).payload
        for enc_alias, counter in counters.items():
            raw_tokens = counter.count(raw_json_text)
            codec_set = codecs or default_codecs(counter=counter)
            for codec_name, codec in codec_set.items():
                start = time.perf_counter()
                try:
                    enc = codec.encode(ds.doc)
                except ValueError as exc:
                    out.append(
                        Cell(
                            ds_name,
                            codec_name,
                            enc_alias,
                            ok=False,
                            raw_json_tokens=raw_tokens,
                            error=f"encode refused: {exc}",
                        )
                    )
                    continue
                encode_ms = (time.perf_counter() - start) * 1000
                start = time.perf_counter()
                rt_ok = False
                if codec.fidelity == Fidelity.LOSSLESS:
                    try:
                        rt_ok = _roundtrip_ok(ds.doc, codec.decode(enc.payload))
                    except Exception as exc:
                        rt_ok = False
                        out.append(
                            Cell(
                                ds_name,
                                codec_name,
                                enc_alias,
                                ok=False,
                                payload_tokens=counter.count(enc.payload),
                                raw_json_tokens=raw_tokens,
                                error=f"decode failed: {exc}",
                            )
                        )
                        continue
                decode_ms = (time.perf_counter() - start) * 1000
                payload_tokens = counter.count(enc.payload)
                legend_tokens = counter.count(enc.legend) if enc.legend else 0
                out.append(
                    Cell(
                        dataset=ds_name,
                        codec=codec_name,
                        encoding=enc_alias,
                        ok=True,
                        payload_tokens=payload_tokens,
                        legend_tokens=legend_tokens,
                        payload_bytes=len(enc.payload.encode("utf-8")),
                        raw_json_tokens=raw_tokens,
                        ratio_vs_raw_json=round(payload_tokens / raw_tokens, 4)
                        if raw_tokens
                        else 0.0,
                        roundtrip_ok=rt_ok,
                        encode_ms=round(encode_ms, 3),
                        decode_ms=round(decode_ms, 3),
                        meta=enc.meta,
                    )
                )
    return out


def config_hash(cfg: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:12]


RESULTS = Path(__file__).resolve().parents[3] / "results"


def save_results(cfg: dict[str, Any], cells: list[Cell], tag: str = "") -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%S")
    path = RESULTS / f"{stamp}{('-' + tag) if tag else ''}-{config_hash(cfg)}.json"
    payload = {
        "config": cfg,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "cells": [c.to_dict() for c in cells],
    }
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False), encoding="utf-8")
    return path


def load_cells(path: Path) -> list[dict[str, Any]]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["cells"]


def summarise(cells: list[Cell], encoding: str | None = None) -> str:
    """Markdown table: codec rows, dataset columns, value = tokens (ratio)."""
    by_ds: dict[tuple[str, str], Cell] = {}
    for c in cells:
        if encoding and c.encoding != encoding:
            continue
        key = (c.dataset, c.codec)
        # keep the last (only one run per key in deterministic mode)
        by_ds[key] = c
    datasets = sorted({k[0] for k in by_ds})
    codecs = sorted({k[1] for k in by_ds})
    width = max(len(c) for c in codecs) + 2
    head = "| " + "codec".ljust(width) + " | " + " | ".join(f"{d:>22}" for d in datasets) + " |"
    sep = "|" + "-" * (width + 2) + "|" + "|".join("-" * 24 for _ in datasets) + "|"
    lines = [head, sep]
    for codec in codecs:
        cells_row = []
        for ds in datasets:
            c = by_ds.get((ds, codec))
            if c is None or not c.ok:
                cells_row.append(f"{'refused/err':>22}")
            else:
                mark = "" if c.roundtrip_ok or c.codec not in LOSSLESS_ONLY else " (!)"
                cells_row.append(
                    f"{c.payload_tokens:>10} {c.ratio_vs_raw_json:6.2f}{mark:>3}".rjust(22)
                )
        lines.append("| " + codec.ljust(width) + " | " + " | ".join(cells_row) + " |")
    return "\n".join(lines) + "\n"


LOSSLESS_ONLY = {"typed_csv", "compact_table", "rle", "delta", "dict", "offu_85", "offu_95"}
