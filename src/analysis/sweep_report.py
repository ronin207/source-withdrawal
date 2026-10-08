#!/usr/bin/env python3
"""Apply the PRE-REGISTERED analysis (src/analysis/SWEEP-ANALYSIS-PLAN.md, sections 4 and 5) to the stored sweep results.

Nothing here goes beyond the plan: Wilson 95% intervals, the baseline reproduction check, the primary contrast at N=100 per kind,
descriptive secondary tables, and the outcome-to-claim row. One rule the plan left loose is fixed here before the results were read:
'out of window' for the clone kind means in_window is False for MORE THAN HALF of its eligible N=100 events.

    python3 src/analysis/sweep_report.py            # prints the report and writes src/analysis/out/SWEEP-REPORT.md
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_lib import OUT, RES_M, wilson  # noqa: E402

TAG = "mistral-latest"
KINDS = ("near", "clone", "far")
BASE_K, BASE_N = 28, 40  # frozen order cohort (A first, A withdrawn), the paper's controlled headline


def pc(k: int, n: int) -> str:
    if n == 0:
        return "0/0"
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.0f}% [{100 * lo:.0f}, {100 * hi:.0f}]"


def main() -> int:
    files = [p for p in sorted((RES_M / "sweep").glob(f"{TAG}-*.json")) if not p.name.startswith("summary-")]
    ev = [json.loads(p.read_text()) for p in files]
    cell: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for e in ev:
        cell[(e["kind"], e["n_distractors"])].append(e)
    elig = {k: [e for e in v if e["eligible"]] for k, v in cell.items()}
    out: list[str] = [f"# Sweep report (pre-registered analysis)", "",
                      f"Events on disk: {len(ev)}; eligible: {sum(len(v) for v in elig.values())}. Plan: `src/analysis/SWEEP-ANALYSIS-PLAN.md`. "
                      "Wilson 95% intervals in percent. One run per event, mistral:latest at temperature 0, Ollama with flash attention and a q8_0 KV cache.", ""]

    # 1. baseline reproduction check
    base = elig[("none", 0)]
    k0, n0 = sum(e["loss"] for e in base), len(base)
    lo0, hi0 = wilson(k0, n0)
    plo, phi = wilson(BASE_K, BASE_N)
    ok = lo0 <= phi and plo <= hi0
    out += ["## 1. Baseline reproduction check (none, N=0)", "",
            f"- sweep baseline: {pc(k0, n0)}", f"- paper order cohort: {pc(BASE_K, BASE_N)}",
            f"- intervals overlap: **{'YES, baseline reproduces' if ok else 'NO, baseline does NOT reproduce'}**", ""]
    if not ok:
        out += ["Pre-registered consequence: the comparison with 28/40 is withheld and the Ollama settings are the first suspect; "
                "arm S1 (RUN-POLICY D1) becomes REQUIRED: ask the user before running it.", ""]

    # 2. primary contrast at N=100
    out += ["## 2. Primary contrast: loss rate at N=100 versus the baseline", "",
            f"Attenuated = point estimate below the baseline's lower Wilson bound ({100 * lo0:.0f}%).", "",
            "| kind | eligible loss at N=100 | attenuated? |", "|---|---|---|"]
    att: dict[str, bool] = {}
    clone_out = False
    for kind in KINDS:
        es = elig.get((kind, 100), [])
        k, n = sum(e["loss"] for e in es), len(es)
        att[kind] = bool(n) and (k / n) < lo0
        out.append(f"| {kind} | {pc(k, n)} | {'yes' if att[kind] else 'no'} |")
        if kind == "clone" and n:
            clone_out = sum(1 for e in es if not e["in_window"]) / n > 0.5
    out.append("")

    # 3. secondary tables (descriptive)
    out += ["## 3. Secondary (descriptive): every cell", "",
            "| kind | N | events | eligible | loss (eligible) | in_window | loss when in_window | loss when outside | branches (eligible) | extractions naming a distractor id |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for (kind, n), es in sorted(elig.items(), key=lambda t: (["none", "near", "clone", "far"].index(t[0][0]), t[0][1])):
        win = [e for e in es if e["in_window"]]; outw = [e for e in es if not e["in_window"]]
        poll = sum(1 for e in es if any("DISTR-" in t for t in e["extracted_B_texts"]))
        br = dict(Counter(e["branch"] for e in es))
        out.append(f"| {kind} | {n} | {len(cell[(kind, n)])} | {len(es)} | {pc(sum(e['loss'] for e in es), len(es))} | {len(win)} | "
                   f"{sum(e['loss'] for e in win)}/{len(win)} | {sum(e['loss'] for e in outw)}/{len(outw)} | {br} | {poll}/{len(es)} |")
    out.append("")
    ineligible = [(e["kind"], e["n_distractors"], e["case"]) for v in cell.values() for e in v if not e["eligible"]]
    out += [f"Ineligible events (an identifier missing before withdrawal): {len(ineligible)}", ""]
    out += ["; ".join(f"{k} N={n} {c}" for k, n, c in ineligible[:30]) + (" ..." if len(ineligible) > 30 else ""), ""] if ineligible else []

    # 4. outcome-to-claim row (plan section 5)
    near, far, clone = att["near"], att["far"], att["clone"]
    if not ok:
        row, text = "WITHHELD", "baseline did not reproduce; see section 1"
    elif not near and not far and not clone:
        row, text = "1", "near, far, clone all not attenuated: the loss does not depend on store size up to 100"
    elif near and far:
        row, text = "2", "near and far attenuated: extra memories change the extractor's behaviour independent of the window; the loss is conditional on a sparse context"
    elif clone and clone_out and not near and not far:
        row, text = "3", "only clone attenuated and out of window: the loss needs A's record surfaced at B's add"
    else:
        row, text = "4", "mixed or unclear: report as exploratory, claim only the N=0 existence result"
    out += ["## 4. Pre-registered outcome row", "",
            f"attenuated at N=100: near={near}, clone={clone}, far={far}; clone mostly out of window: {clone_out}", f"**Row {row}**: {text}", "",
            "The plan's text consequences for that row are in `SWEEP-ANALYSIS-PLAN.md` section 5. Whatever the row: a loss-free 'stored twice' event is correct by "
            "redundant storage, not by recording support; `clone` also changes extraction content (last column of section 3).", ""]
    # 5. EXPLORATORY, post-hoc, NOT pre-registered: written after reading section 3. Descriptive only; do not claim from it without saying so.
    out += ["## 5. Exploratory (post-hoc, not pre-registered)", ""]
    ins = [e for kd in KINDS for n in (10, 30, 100) for e in elig.get((kd, n), []) if e["in_window"]]
    outs = [e for kd in KINDS for n in (10, 30, 100) for e in elig.get((kd, n), []) if not e["in_window"]]
    out += [f"- pooled over all distractor cells: loss when A's record WAS among the memories Mem0 retrieved: {pc(sum(e['loss'] for e in ins), len(ins))}; "
            f"when it was NOT: {pc(sum(e['loss'] for e in outs), len(outs))} (baseline N=0, always in window: {pc(k0, n0)})"]
    for kd in KINDS:
        a = {e["case"]: e for e in elig.get((kd, 30), [])}; b = {e["case"]: e for e in elig.get((kd, 100), [])}
        both = [c for c in a if c in b]
        same_txt = sum(1 for c in both if a[c]["extracted_B_texts"] == b[c]["extracted_B_texts"])
        same_loss = sum(1 for c in both if a[c]["loss"] == b[c]["loss"])
        out.append(f"- {kd}: N=30 versus N=100 per case: identical extraction in {same_txt}/{len(both)}, identical loss outcome in {same_loss}/{len(both)}")
    out += ["", "Reading aid: Mem0 shows the extractor only the ten nearest memories, so beyond the point where the ten are filled, a larger N may change nothing the extractor sees. "
            "Identical extractions at N=30 and N=100 would support that; it is a hypothesis, because the retrieved ids were not recorded.", ""]
    OUT.mkdir(exist_ok=True)
    (OUT / "SWEEP-REPORT.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
