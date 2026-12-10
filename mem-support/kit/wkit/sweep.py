"""The window sweep: replay of the paper's stored sweep (no models) and the entry point of the live runner (Mem0 only).

The sweep asks how often Mem0's add-time duplicate suppression loses a claim that two sources state, when the first writer's source is withdrawn,
as other memories are added. It is a boundary probe on one extractor and one run per event, not a growth curve and not a prevalence estimate.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .runner import DATA
from .score import wilson

HERE = Path(__file__).resolve().parent
KINDS = ("none", "near", "clone", "far")
# the paper's Table 6 and the figures quoted next to it: eligible losses of 40 per cell
PAPER_LOSSES = {("none", 0): 32, ("near", 10): 14, ("near", 30): 8, ("near", 100): 8, ("clone", 10): 0, ("clone", 30): 0, ("clone", 100): 0,
                ("far", 10): 15, ("far", 30): 13, ("far", 100): 13}
PAPER_COINCIDENCE = (103, 103, 297, 297)  # single-tag events lost / single-tag events; other events kept / other events
PAPER_RETRIEVED = (69, 197, 2, 163)       # N>0 events: loss when A's record was retrieved, retrieved events, loss when not, not-retrieved events


def load_events() -> list[dict]:
    return json.loads((DATA / "replay" / "sweep_runs.json").read_text())["events"]


def cells(events: list[dict]) -> dict:
    by = defaultdict(list)
    for e in events:
        if e["eligible"]:
            by[(e["kind"], e["n"])].append(e)
    return by


def summary(events: list[dict]) -> dict:
    by = cells(events)
    out = {}
    for key, es in by.items():
        win = [e for e in es if e["in_window"]]
        out[key] = {"eligible": len(es), "loss": sum(e["loss"] for e in es), "in_window": len(win), "loss_in_window": sum(e["loss"] for e in win),
                    "loss_outside_window": sum(e["loss"] for e in es if not e["in_window"]), "branches": dict(Counter(e["branch"] for e in es))}
    add = [e for e in events if e["eligible"] and e["n"] > 0]
    ret = [e for e in add if e["in_window"]]
    out["pooled"] = {"retrieved": (sum(e["loss"] for e in ret), len(ret)), "not_retrieved": (sum(e["loss"] for e in add if not e["in_window"]), sum(1 for e in add if not e["in_window"]))}
    st = [e for e in events if e["eligible"] and e["single_tag"]]
    ot = [e for e in events if e["eligible"] and not e["single_tag"]]
    out["coincidence"] = (sum(e["loss"] for e in st), len(st), sum(1 for e in ot if not e["loss"]), len(ot))
    return out


def markdown(events: list[dict]) -> str:
    sm = summary(events)
    pc = lambda k, n: f"{k}/{n} ({100 * wilson(k, n)[0]:.0f} to {100 * wilson(k, n)[1]:.0f}%)"
    out = ["# Window sweep (replay of the paper's stored events)", "", "Shared claim lost after withdrawing A (A first). Intervals are 95% Wilson and treat events as independent although the 40 cases recur in every condition.", "",
           "| added memories | N | eligible | loss | A's record retrieved | loss when retrieved | branches |", "|---|---|---|---|---|---|---|"]
    for kind in KINDS:
        for key in sorted(k for k in sm if isinstance(k, tuple) and k[0] == kind):
            c = sm[key]
            out.append(f"| {kind} | {key[1]} | {c['eligible']} | {pc(c['loss'], c['eligible'])} | {c['in_window']}/{c['eligible']} | {c['loss_in_window']}/{c['in_window']} | {c['branches']} |")
    a, b, c_, d = sm["coincidence"]
    out += ["", f"Loss coincides with the shared claim being stored once under A's tag alone: {a}/{b} such events lost it, {c_}/{d} other events kept it. Tag-based deletion implies this; what varies is how often the store reaches that state.",
            f"Post hoc: among the events with added memories, loss when A's record was retrieved {sm['pooled']['retrieved'][0]}/{sm['pooled']['retrieved'][1]}, when it was not {sm['pooled']['not_retrieved'][0]}/{sm['pooled']['not_retrieved'][1]} (the latter are one case, hr04, at N=30 and N=100).", ""]
    return "\n".join(out)


def check(events: list[dict]) -> list[tuple[str, bool, str]]:
    sm = summary(events)
    res = [(f"{k[0]} N={k[1]}", sm[k]["eligible"] == 40 and sm[k]["loss"] == v, f"kit {sm[k]['loss']}/{sm[k]['eligible']} vs paper {v}/40") for k, v in PAPER_LOSSES.items()]
    res.append(("tag coincidence", sm["coincidence"] == PAPER_COINCIDENCE, f"kit {sm['coincidence']} vs paper {PAPER_COINCIDENCE}"))
    got = (*sm["pooled"]["retrieved"], *sm["pooled"]["not_retrieved"])
    res.append(("retrieved versus not (post hoc)", got == PAPER_RETRIEVED, f"kit {got} vs paper {PAPER_RETRIEVED}"))
    return res


def run_live(cases: str | None, ns: str, kinds: str, model: str | None, out: str | None, extra: list[str]) -> int:
    env = dict(os.environ)
    env["SWEEP_N"], env["SWEEP_KINDS"] = ns, kinds
    if cases:
        env["SWEEP_CASES"] = cases
    if model:
        env["SWEEP_MODEL"] = model
    if out:
        env["SWEEP_ROOT"] = out
    return subprocess.call([sys.executable, str(HERE / "sweep_mem0.py"), *extra], env=env)
