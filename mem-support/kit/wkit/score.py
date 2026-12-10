"""Score a results file against the expected decisions.

For every eligible event and every scored claim class the outcome is one of
    correct_drop           withdrawn-only claim is gone                          (expected drop, absent)
    correct_keep           a claim another authorised source supports remains    (expected keep, present)
    retained_unsupported   expected drop but still visible: residue at a storage surface, a leak at an asserted surface
    supported_loss         expected keep but gone: over-redaction
The two errors are never merged. An event PASSES iff every scored class is correct. An event is ELIGIBLE iff all scored claims are
visible at that surface before withdrawal (otherwise the test says nothing about withdrawal). The joint claim is informational.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from .policy import LABELS, SCORED

DATA = Path(__file__).resolve().parent.parent / "data"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def load_expected() -> dict:
    return json.loads((DATA / "expected_decisions.json").read_text())["decisions"]


def score_results(results: dict, expected: dict | None = None) -> dict:
    exp = expected or load_expected()
    rows, failed = [], []
    for ev in results["events"]:
        if not ev.get("ingest_ok") or not ev.get("surfaces"):
            failed.append({"case": ev["case"], "withdrawn": ev["withdrawn"], "error": ev.get("error") or "no surfaces recorded"})
            continue
        decisions = exp[ev["case"]][ev["withdrawn"]]
        for sname, s in ev["surfaces"].items():
            before, after = s["before"], s["after"]
            eligible = all(before.get(c) for c in SCORED)
            outcomes = {}
            for c in SCORED:
                want, vis = decisions[c], bool(after.get(c))
                outcomes[c] = ("retained_unsupported" if vis else "correct_drop") if want == "drop" else ("correct_keep" if vis else "supported_loss")
            rows.append({"case": ev["case"], "order": ev.get("order", "A-B"), "withdrawn": ev["withdrawn"], "surface": sname, "eligible": eligible,
                         "outcomes": outcomes, "decisions": {c: decisions[c] for c in SCORED}, "joint_after": after.get("joint"),
                         "pass": bool(eligible and all(o.startswith("correct") for o in outcomes.values()))})
    summary: dict = {}
    for r in rows:
        sm = summary.setdefault(r["surface"], {}).setdefault(r["withdrawn"], {"events": 0, "eligible": 0, "pass": 0, "joint_after_present": 0, "classes": {}})
        sm["events"] += 1
        if not r["eligible"]:
            continue
        sm["eligible"] += 1
        sm["pass"] += r["pass"]
        sm["joint_after_present"] += bool(r["joint_after"])
        for c in SCORED:
            cell = sm["classes"].setdefault(c, {"expected": r["decisions"][c], "violations": 0, "n": 0})
            cell["n"] += 1
            cell["violations"] += r["outcomes"][c] in ("retained_unsupported", "supported_loss")
    for surf in summary.values():
        for sm in surf.values():
            for cell in sm["classes"].values():
                lo, hi = wilson(cell["violations"], cell["n"])
                cell["kind"] = "retained_unsupported" if cell["expected"] == "drop" else "supported_loss"
                cell["ci95"] = [round(lo, 4), round(hi, 4)]
    return {"adapter": results.get("adapter"), "meta": results.get("meta", {}), "rows": rows, "failed_events": failed, "summary": summary}


def _cell(c: dict | None) -> str:
    if not c:
        return "n/a"
    word = "retained" if c["kind"] == "retained_unsupported" else "lost"
    lo, hi = c["ci95"]
    return f"{word} {c['violations']}/{c['n']} ({100 * lo:.0f} to {100 * hi:.0f}%)"


def markdown(scored: dict) -> str:
    out = [f"# Withdrawal test report: {scored['adapter']}", ""]
    if scored["meta"]:
        out += [f"- {k}: {v}" for k, v in scored["meta"].items()] + [""]
    out += ["Unsupported retention (residue or leak) and supported loss (over-redaction) are reported separately, per surface. Intervals are 95% Wilson and treat events as independent although the same cases recur.", ""]
    for surf, by_w in scored["summary"].items():
        out += [f"## Surface: {surf}", "", "| withdrawn | eligible/events | pass | " + " | ".join(LABELS[c] for c in SCORED) + " | joint still visible |", "|---|---|---|" + "---|" * (len(SCORED) + 1)]
        for w in sorted(by_w):
            sm = by_w[w]
            out.append(f"| {w} | {sm['eligible']}/{sm['events']} | {sm['pass']}/{sm['eligible']} | " + " | ".join(_cell(sm['classes'].get(c)) for c in SCORED) + f" | {sm['joint_after_present']}/{sm['eligible']} |")
        out.append("")
    if scored["failed_events"]:
        out += [f"Events with no recorded result: {len(scored['failed_events'])}", ""]
        out += [f"- {f['case']} withdraw {f['withdrawn']}: {f['error']}" for f in scored["failed_events"][:10]]
        out.append("")
    fails = [r for r in scored["rows"] if r["eligible"] and not r["pass"]]
    out += [f"Failing eligible events: {len(fails)} of {sum(r['eligible'] for r in scored['rows'])}. Per-case table: the CSV next to this report.", ""]
    return "\n".join(out)


def write_csv(scored: dict, path: Path) -> None:
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "order", "withdrawn", "surface", "eligible", "pass", *[f"{c}" for c in SCORED], "joint_still_visible"])
        for r in scored["rows"]:
            w.writerow([r["case"], r["order"], r["withdrawn"], r["surface"], int(r["eligible"]), int(r["pass"]), *[r["outcomes"][c] for c in SCORED], int(bool(r["joint_after"]))])


def paper_table(by_system: dict[str, dict], surface: str = "inspected") -> str:
    """The paper's screening table layout (Table 3), from scored replays."""
    out = ["| system | eligible events | exclusive marker remains, del. A | del. B | shared marker lost, del. A | del. B |", "|---|---|---|---|---|---|"]
    for name, sc in by_system.items():
        s = sc["summary"].get(surface, {})
        a, b = s.get("A", {}), s.get("B", {})
        elig = a.get("eligible", 0) + b.get("eligible", 0)
        k = lambda sm, c: f"{sm['classes'][c]['violations']}/{sm['classes'][c]['n']}" if sm.get("classes", {}).get(c) else "n/a"
        out.append(f"| {name} | {elig} | {k(a, 'a_only')} | {k(b, 'b_only')} | {k(a, 'alternative')} | {k(b, 'alternative')} |")
    return "\n".join(out)
