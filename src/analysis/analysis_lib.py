"""Shared helpers for the stored-data analyses. Stdlib only; reads src/*/results, writes nothing outside src/analysis/out."""
from __future__ import annotations

import json
import math
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
CC = SRC / "common-corpus"
MC = SRC / "mem0-cohorts"
RC = SRC / "recovery-check"
RES_C, RES_M, RES_R = CC / "results", MC / "results", RC / "results"
OUT = Path(__file__).resolve().parent / "out"


def load(path: Path | str) -> object:
    return json.loads(Path(path).read_text())


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for k successes of n."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def pct(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.0f}% [{100 * lo:.0f}, {100 * hi:.0f}]" if n else f"{k}/{n}"
