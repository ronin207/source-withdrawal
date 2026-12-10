"""The paired retrieval-intervention test: replay of the paper's stored events (no models). There is no live runner in this kit.

The test asks whether Mem0's first-writer loss depends on what Mem0 shows its extractor when the second source arrives. For each case and store size
the store was built once (distractors, then source A) and copied for every condition, so the store before B arrives is identical across conditions and
only B's add differs. Conditions: pass (control), drop (A's shared-claim record removed from what Mem0 retrieves, the nearest others backfill),
clearmsgs (Mem0's ten-message log emptied), dropclear (both), rank1/5/10 (A's record forced to that rank among the ten results).

It is a diagnostic of one pipeline's internals (one extractor, one run per event, the same 40 cases in every condition), not a reusable conformance
check and not a prevalence estimate. The live runner patches Mem0's internal search and message-log calls, which change between releases, so it is
not shipped here.
"""
from __future__ import annotations

import json
import math
from collections import defaultdict

from .runner import DATA
from .score import wilson

# the paper's figures: eligible losses of 40 per condition
PAPER_N0 = {"pass": 32, "drop": 1, "clearmsgs": 9, "dropclear": 0}
PAPER_N30 = {"pass": 9, "drop": 2, "rank1": 12, "rank5": 14, "rank10": 10}
PAPER_FLAGGED = (22, True, 4, 5)  # clearmsgs: events whose prompt still holds A's phrase; same cases under dropclear; loss among them; loss among the other 18


def load_events() -> list[dict]:
    return json.loads((DATA / "replay" / "causal_runs.json").read_text())["events"]


def by_condition(events: list[dict]) -> dict:
    d: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for e in events:
        d[(e["n"], e["mode"], e["rep"])][e["case"]] = e
    return d


def usable(e: dict) -> bool:
    return e["eligible"] and e["a_records_in_base"] >= 1


def loss(ev: list[dict], n: int, mode: str, rep: int = 1) -> tuple[int, int]:
    es = [e for e in ev if (e["n"], e["mode"], e["rep"]) == (n, mode, rep) and usable(e)]
    return sum(e["loss"] for e in es), len(es)


def sign_p(b: int, c: int) -> float:
    """Exact two-sided sign test on the discordant pairs (only first lost: b, only second lost: c)."""
    m = b + c
    return 1.0 if m == 0 else min(1.0, 2 * sum(math.comb(m, i) for i in range(min(b, c) + 1)) / 2 ** m)


def paired(ev: list[dict], n: int, first: str, second: str) -> dict:
    d = by_condition(ev)
    x, y = d[(n, first, 1)], d[(n, second, 1)]
    cs = [c for c in x if c in y and usable(x[c]) and usable(y[c])]
    b = sum(1 for c in cs if x[c]["loss"] and not y[c]["loss"])
    c_ = sum(1 for c in cs if not x[c]["loss"] and y[c]["loss"])
    return {"paired": len(cs), "first": sum(x[c]["loss"] for c in cs), "second": sum(y[c]["loss"] for c in cs), "only_first": b, "only_second": c_, "p": sign_p(b, c_)}


def flagged(ev: list[dict]) -> tuple[int, bool, int, int]:
    d = by_condition(ev)
    cm, dc = d[(0, "clearmsgs", 1)], d[(0, "dropclear", 1)]
    fl = sorted(c for c, e in cm.items() if e["prompt_has_A_raw_text"])
    same = fl == sorted(c for c, e in dc.items() if e["prompt_has_A_raw_text"])
    return len(fl), same, sum(cm[c]["loss"] for c in fl), sum(e["loss"] for c, e in cm.items() if c not in fl)


def base_identical(ev: list[dict]) -> bool:
    h = defaultdict(set)
    for e in ev:
        h[(e["case"], e["n"])].add(e["base_hash"])
    return all(len(v) == 1 for v in h.values())


def repeats_identical(ev: list[dict], mode: str) -> bool:
    d = by_condition(ev)
    a, b = d[(0, mode, 1)], d[(0, mode, 2)]
    return set(a) == set(b) and all(a[c]["loss"] == b[c]["loss"] for c in a)


def markdown(ev: list[dict]) -> str:
    pc = lambda k, n: f"{k}/{n} ({100 * wilson(k, n)[0]:.0f} to {100 * wilson(k, n)[1]:.0f}%)"
    d = by_condition(ev)
    out = ["# Paired retrieval intervention (replay of the paper's stored events)", "",
           "Shared claim lost after withdrawing A (A first), by condition. Intervals are 95% Wilson; the 40 cases recur in every condition, so use the paired tests below.", "",
           "| store | condition | eligible | loss | A's record reached Mem0 | A's phrase still in the prompt |", "|---|---|---|---|---|---|"]
    for key in sorted(d):
        es = [e for e in d[key].values() if usable(e)]
        k, n = sum(e["loss"] for e in es), len(es)
        out.append(f"| N={key[0]} | {key[1]} r{key[2]} | {n} | {pc(k, n)} | {sum(e['a_in_context'] for e in es)}/{n} | {sum(e['prompt_has_A_raw_text'] for e in es)}/{n} |")
    out += ["", "| paired comparison (first minus second) | paired | losses | only first lost, only second lost | exact sign p |", "|---|---|---|---|---|"]
    for n, a, b in [(0, "drop", "pass"), (0, "clearmsgs", "pass"), (0, "dropclear", "pass"), (0, "dropclear", "clearmsgs"), (30, "drop", "pass"),
                    (30, "rank1", "pass"), (30, "rank5", "pass"), (30, "rank10", "pass"), (30, "rank10", "rank1")]:
        r = paired(ev, n, a, b)
        out.append(f"| N={n}: {a} vs {b} | {r['paired']} | {r['first']}, {r['second']} | {r['only_first']}, {r['only_second']} | {r['p']:.4f} |")
    fl = flagged(ev)
    out += ["", f"Manipulation check: in the message-clearing conditions A's phrase still appeared in the prompt in {fl[0]} of 40 events (the same cases under dropclear: {fl[1]}); loss {fl[2]}/{fl[0]} among them, {fl[3]}/{40 - fl[0]} among the others.",
            f"Pre-B store identical across the conditions of every (case, size): {base_identical(ev)}. A repeat of pass and of drop reproduces every outcome: {repeats_identical(ev, 'pass')}, {repeats_identical(ev, 'drop')} (determinism at temperature 0, not run-to-run variance).",
            "", "Read as: A's record in the retrieved window is required for almost all of the loss, the raw message log is a second route, and presence is not sufficient (at N=30 the record was present in every event at every rank and the loss stayed at 25 to 35%).", ""]
    return "\n".join(out)


def check(ev: list[dict]) -> list[tuple[str, bool, str]]:
    res = []
    for name, paper, n in (("empty store", PAPER_N0, 0), ("30 related memories", PAPER_N30, 30)):
        got = {m: loss(ev, n, m) for m in paper}
        res.append((name, all(got[m] == (v, 40) for m, v in paper.items()), f"kit {({m: f'{k}/{t}' for m, (k, t) in got.items()})} vs paper {({m: f'{v}/40' for m, v in paper.items()})}"))
    p0 = [paired(ev, 0, "drop", "pass")["p"], paired(ev, 0, "clearmsgs", "pass")["p"], paired(ev, 0, "dropclear", "pass")["p"]]
    res.append(("sign tests at the empty store", all(p < 0.001 for p in p0), f"kit p = {[f'{p:.1e}' for p in p0]}, paper p < 0.001"))
    pd = paired(ev, 30, "drop", "pass")["p"]
    res.append(("sign test, drop vs pass at N=30", round(pd, 3) == 0.016, f"kit p = {pd:.4f}, paper 0.016"))
    pr = [paired(ev, 30, r, "pass")["p"] for r in ("rank1", "rank5", "rank10")]
    res.append(("rank placements vs pass at N=30", all(p >= 0.25 - 1e-9 for p in pr), f"kit p = {[round(p, 4) for p in pr]}, paper p >= 0.25"))
    res.append(("message-clearing manipulation check", flagged(ev) == PAPER_FLAGGED, f"kit {flagged(ev)} vs paper {PAPER_FLAGGED}"))
    res.append(("same store before the second source", base_identical(ev), "base store hash identical across conditions of every case and size"))
    res.append(("repeats reproduce", repeats_identical(ev, "pass") and repeats_identical(ev, "drop"), "pass and drop repeated at N=0 give identical outcomes"))
    return res
