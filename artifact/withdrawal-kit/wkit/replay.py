"""Re-score the paper's stored runs (no models needed) and check them against the paper's screening table (Table 3)."""
from __future__ import annotations

import json

from .runner import DATA
from .score import score_results

# eligible events; exclusive marker remains (del. A, del. B); shared marker lost (del. A, del. B)   [paper, Table 3]
PAPER_TABLE3 = {
    "graphiti": (40, "15/20", "12/20", "0/20", "0/20"),
    "mem0": (76, "2/38", "0/38", "5/38", "0/38"),
    "cognee": (78, "0/39", "0/39", "0/39", "0/39"),
}


def replay_scores() -> dict[str, dict]:
    runs = json.loads((DATA / "replay" / "paper_runs.json").read_text())["systems"]
    out = {}
    for name, run in runs.items():
        sc = score_results({"adapter": f"paper run: {name}", "meta": {"model": run["model"], "surface": run["surface"]}, "events": run["events"]})
        out[name] = sc
    return out


def row_from(sc: dict) -> tuple:
    s = sc["summary"]["inspected"]
    a, b = s["A"], s["B"]
    k = lambda sm, c: f"{sm['classes'][c]['violations']}/{sm['classes'][c]['n']}"
    return (a["eligible"] + b["eligible"], k(a, "a_only"), k(b, "b_only"), k(a, "alternative"), k(b, "alternative"))


def check(scores: dict[str, dict]) -> list[tuple[str, bool, str]]:
    res = []
    for name, want in PAPER_TABLE3.items():
        got = row_from(scores[name])
        res.append((name, got == want, f"kit {got} vs paper {want}"))
    return res
