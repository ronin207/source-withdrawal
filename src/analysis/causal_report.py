#!/usr/bin/env python3
"""Apply the PRE-REGISTERED analysis of the causal retrieval-intervention test (src/analysis/SWEEP-ANALYSIS-PLAN.md, addendum 2).

Paired by case (every condition of a case and store size starts from one shared store). Rates carry 95% Wilson intervals; comparisons use the exact
two-sided binomial (sign) test on discordant pairs, alpha 0.05, descriptive. Nothing beyond the plan is computed.

    python3 src/analysis/causal_report.py                 # reads src/mem0-cohorts/results/causal, writes src/analysis/out/CAUSAL-REPORT.md
    python3 src/analysis/causal_report.py --dir DIR       # another results directory (for tests)
"""
from __future__ import annotations

import glob
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_lib import OUT, SRC, wilson  # noqa: E402

TAG = "mistral-latest"


def sign_p(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def pct(k: int, n: int) -> str:
    if n == 0:
        return "0/0"
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.0f}% ({100 * lo:.0f} to {100 * hi:.0f}%)"


def load(d: Path) -> list[dict]:
    return [json.loads(Path(f).read_text()) for f in sorted(glob.glob(str(d / f"{TAG}-*.json")))]


def main() -> int:
    d = Path(sys.argv[sys.argv.index("--dir") + 1]) if "--dir" in sys.argv else SRC / "mem0-cohorts" / "results" / "causal"
    ev = load(d)
    if not ev:
        print(f"no events in {d}")
        return 1
    cond = lambda e: (e["n"], e["mode"], e["rep"])
    by: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for e in ev:
        by[cond(e)][e["case"]] = e
    out = ["# Causal retrieval-intervention report (pre-registered analysis)", "",
           f"Events: {len(ev)}; conditions: {len(by)}; cases: {len({e['case'] for e in ev})}. Plan: `src/analysis/SWEEP-ANALYSIS-PLAN.md`, addendum 2. mistral:latest, temperature 0, one run per event.", ""]

    # manipulation checks
    out += ["## 1. Manipulation checks", "", "| condition | events | A's record in what Mem0 received | A's raw text in the prompt |", "|---|---|---|---|"]
    problems = []
    for key in sorted(by, key=lambda k: (k[0], k[1], k[2])):
        es = [e for e in by[key].values() if e["a_shared_records_in_base"] >= 1]
        ai = sum(1 for e in es if e["a_in_context"]); raw = sum(1 for e in es if e["prompt_has_A_raw_text"])
        out.append(f"| N={key[0]} {key[1]} r{key[2]} | {len(es)} | {ai}/{len(es)} | {raw}/{len(es)} |")
        mode = key[1]
        if mode in ("drop", "dropclear") and ai:
            problems.append(f"{key}: A's record still reached Mem0 in {ai} events")
        if mode.startswith("rank") and ai != len(es):
            problems.append(f"{key}: A's record was not placed in {len(es) - ai} events")
        if mode in ("clearmsgs", "dropclear") and raw:
            problems.append(f"{key}: A's raw text still in the prompt in {raw} events")
        if mode in ("pass", "drop", "clearmsgs") + tuple(f"rank{r}" for r in (1, 5, 10)) and mode not in ("clearmsgs",) and key[1] != "dropclear" and raw != len(es):
            problems.append(f"{key}: A's raw text missing from the prompt in {len(es) - raw} events")
    hashes = defaultdict(set)
    for e in ev:
        hashes[(e["case"], e["n"])].add(e["base_hash"])
    split = [k for k, v in hashes.items() if len(v) > 1]
    out += ["", f"Pre-B store identical across the conditions of every (case, size): **{'YES' if not split else 'NO: ' + str(split[:5])}**.",
            "Manipulation problems: " + ("none" if not problems else "; ".join(problems)), ""]

    # rates
    out += ["## 2. Loss of the shared claim after withdrawing A, by condition (eligible events whose base store holds an A record of the claim)", "",
            "| condition | eligible | loss | branches |", "|---|---|---|---|"]
    rate: dict[tuple, tuple[int, int]] = {}
    for key in sorted(by, key=lambda k: (k[0], k[1], k[2])):
        es = [e for e in by[key].values() if e["eligible"] and e["a_shared_records_in_base"] >= 1]
        k_, n_ = sum(e["loss"] for e in es), len(es)
        rate[key] = (k_, n_)
        out.append(f"| N={key[0]} {key[1]} r{key[2]} | {n_} | {pct(k_, n_)} | {dict(Counter(e['branch'] for e in es))} |")
    out.append("")

    def paired(x: tuple, y: tuple) -> dict | None:
        if x not in by or y not in by:
            return None
        cs = [c for c in by[x] if c in by[y] and by[x][c]["eligible"] and by[y][c]["eligible"] and by[x][c]["a_shared_records_in_base"] >= 1]
        b = sum(1 for c in cs if by[x][c]["loss"] and not by[y][c]["loss"])
        c_ = sum(1 for c in cs if not by[x][c]["loss"] and by[y][c]["loss"])
        lx, ly = sum(by[x][c]["loss"] for c in cs), sum(by[y][c]["loss"] for c in cs)
        return {"n": len(cs), "x": lx, "y": ly, "x_only": b, "y_only": c_, "p": sign_p(b, c_), "diff_pts": 100 * (lx - ly) / len(cs) if cs else float("nan")}

    comps = [("N=0: drop vs pass", (0, "drop", 1), (0, "pass", 1)), ("N=0: clearmsgs vs pass", (0, "clearmsgs", 1), (0, "pass", 1)), ("N=0: dropclear vs pass", (0, "dropclear", 1), (0, "pass", 1)),
             ("N=0: dropclear vs drop", (0, "dropclear", 1), (0, "drop", 1)), ("N=0: dropclear vs clearmsgs", (0, "dropclear", 1), (0, "clearmsgs", 1)),
             ("noise N=0: pass repeat vs pass", (0, "pass", 2), (0, "pass", 1)), ("noise N=0: drop repeat vs drop", (0, "drop", 2), (0, "drop", 1)),
             ("N=30: drop vs pass", (30, "drop", 1), (30, "pass", 1)), ("N=30: rank1 vs pass", (30, "rank1", 1), (30, "pass", 1)), ("N=30: rank5 vs pass", (30, "rank5", 1), (30, "pass", 1)),
             ("N=30: rank10 vs pass", (30, "rank10", 1), (30, "pass", 1)), ("N=30: rank10 vs rank1", (30, "rank10", 1), (30, "rank1", 1)), ("N=30: drop vs rank10", (30, "drop", 1), (30, "rank10", 1))]
    out += ["## 3. Paired comparisons (first minus second)", "", "| comparison | paired cases | losses (first, second) | only first lost, only second lost | difference | exact sign p |", "|---|---|---|---|---|---|"]
    res = {}
    for name, x, y in comps:
        r = paired(x, y)
        res[name] = r
        if r:
            out.append(f"| {name} | {r['n']} | {r['x']}, {r['y']} | {r['x_only']}, {r['y_only']} | {r['diff_pts']:+.0f} points | {r['p']:.4f} |")
    out.append("")

    # pre-registered decisions
    def involved(name: str) -> bool | None:
        r = res.get(name)
        return None if not r else ((-r["diff_pts"]) >= 20 and r["p"] < 0.05)
    ret, raw = involved("N=0: drop vs pass"), involved("N=0: clearmsgs vs pass")
    dc = res.get("N=0: dropclear vs pass")
    lowest = None
    if all(k in rate for k in [(0, "pass", 1), (0, "drop", 1), (0, "clearmsgs", 1), (0, "dropclear", 1)]):
        rr = {m: rate[(0, m, 1)][0] / max(1, rate[(0, m, 1)][1]) for m in ("pass", "drop", "clearmsgs", "dropclear")}
        lowest = rr["dropclear"] <= min(rr.values())
    noise = None
    for nm in ("noise N=0: pass repeat vs pass",):
        r = res.get(nm)
        if r:
            noise = (r["x_only"] + r["y_only"]) / r["n"] > 0.25
    rank = res.get("N=30: rank10 vs rank1")
    out += ["## 4. Pre-registered decisions", "",
            f"- Retrieval route involved (loss(drop) lower than loss(pass) by at least 20 points, p below 0.05): **{ret}**",
            f"- Raw-message route involved (same for clearmsgs): **{raw}**",
            f"- Both routes (both above, and dropclear lowest of the four): **{(bool(ret) and bool(raw) and bool(lowest)) if ret is not None and raw is not None and lowest is not None else None}**",
            f"- Neither alone explains it (dropclear not lower than pass by 20 points): **{None if not dc else not ((-dc['diff_pts']) >= 20)}**",
            f"- Rank effect (rank10 differs from rank1, p below 0.05): **{None if not rank else rank['p'] < 0.05}**",
            f"- Run-to-run noise (pass versus its repeat disagree on more than a quarter of cases): **{noise}**", "",
            "A `None` means the conditions needed for that decision are not in the data. Read section 3 for the sizes; the decisions apply the rules fixed before the run.", ""]
    OUT.mkdir(exist_ok=True)
    (OUT / "CAUSAL-REPORT.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
