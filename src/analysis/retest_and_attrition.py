#!/usr/bin/env python3
"""(1) Retest denominators and the case-level table behind 'initial strict 11 of 35 versus retest 14 of 35'.
(2) Eligible versus excluded cases for the three systems (attrition), descriptive only.

    python3 src/analysis/retest_and_attrition.py     # prints both, writes out/retest_case_table.csv, out/attrition.json
"""
from __future__ import annotations

import csv
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_lib import CC, OUT, RES_C, load  # noqa: E402


def retest() -> dict:
    sec = load(RES_C / "nativereader_second_annotator_ANALYSIS.json")
    v2 = load(RES_C / "nativereader_strict_human_ANALYSIS_v2.json")
    scripted = load(RES_C / "nativereader_strict_predicate_ANALYSIS.json")
    reb = load(RES_C / "nativereader_reblind_ANALYSIS.json")
    gemma = {r["id"] for r in load(RES_C / "nativereader_recovery_results.json")["rows"]}
    cases = sorted(reb["query_sensitivity_per_case"])
    rubric, first, scr = set(v2["rubric_cases"]), set(v2["strict_cases"]), set(scripted["strict_cases"])
    second = set(sec["second_annotator"]["strict_cases"])
    rows = []
    for c in cases:
        rows.append({"case": c, "extractor": "gemma3:12b" if c in gemma else "llama3.1:8b",
                     "rubric_post": c in rubric, "strict_initial": c in first, "strict_scripted": c in scr,
                     "strict_retest": c in second, "changed_initial_to_retest": (c in first) != (c in second)})
    OUT.mkdir(exist_ok=True)
    with open(OUT / "retest_case_table.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    dis = []
    for d in sec["disagreements_for_adjudication"]:
        first_lab = d["first"].get("LABEL") if isinstance(d["first"], dict) else d["first"]
        dis.append({"probe": d["probe_uid"], "first": first_lab, "second": d["second"].get("LABEL")})
    return {
        "denominators": {
            "items_labelled_in_retest": sec["n_probes"],
            "of_which_post_deletion": reb["n_post_deletion"], "of_which_b_only": reb["n_b_only"],
            "retest_rubric_asserting_probes": sec["second_annotator"]["rubric_probes"],
            "retest_strict_probes": sec["second_annotator"]["strict_probes"],
            "first_pass_rubric_probes": v2["rubric_confirmed_probes"], "first_pass_strict_probes": v2["strict_confirmed_probes"],
            "retest_strict_cases": len(second), "initial_strict_cases": len(first), "cases_in_study": len(cases),
        },
        "agreement": {"asserts_kappa": sec["agreement_ASSERTS"]["kappa"], "asserts_percent": sec["agreement_ASSERTS"]["percent"],
                      "carrier_kappa": sec["agreement_CARRIER"]["kappa"], "carrier_percent": sec["agreement_CARRIER"]["percent"]},
        "cases_changed_initial_to_retest": [r["case"] for r in rows if r["changed_initial_to_retest"]],
        "cases_lost_in_retest": sorted(first - second), "cases_gained_in_retest": sorted(second - first),
        "n_disagreements": sec["n_disagreements"], "disagreements": dis,
        "retest_b_only_assertions": sec["bonly_asserts_second"],
        "note": "Disagreement adjudication status is not recorded in these files; check nativereader_adjudication_blinded.json.",
    }


def eligible(e: dict, with_before: bool = True) -> bool:
    return bool(e.get("ingest_ok")) and all(e["before_present"][c] for c in ("blue", "amber", "green"))


def attrition() -> dict:
    corpus = {c["id"]: c for c in load(CC / "corpus-v3.json")}
    files = {"Graphiti": "zep_approachii_result-llama318b.json", "Mem0": "mem0_approachii_result-llama318b.json",
             "Cognee": "cognee_approachii_fresh_result-llama318b.json"}
    out: dict = {}
    for name, f in files.items():
        ev = load(RES_C / f)["events"]
        ok_events = [e for e in ev if (e.get("ingest_ok") and (all(e["before_present"][c] for c in ("blue", "amber", "green")) if "before_present" in e else True))]
        missing = [e for e in ev if "before_present" in e and not all(e["before_present"][c] for c in ("blue", "amber", "green"))]
        ingest_fail = [e for e in ev if not e.get("ingest_ok") and e not in missing]
        by_case: dict[str, set] = {}
        for e in ev:
            by_case.setdefault(e["case"], set())
            if e in ok_events:
                by_case[e["case"]].add(e["revocation"])
        elig_both = {c for c, d in by_case.items() if d == {"revoke_A", "revoke_B"}}
        elig_any = {c for c, d in by_case.items() if d}
        excl = sorted(set(by_case) - elig_any)
        partial = sorted(elig_any - elig_both)

        def desc(cs: set[str]) -> dict:
            la = [len(corpus[c]["source_a"]) for c in cs]; lb = [len(corpus[c]["source_b"]) for c in cs]
            return {"n_cases": len(cs), "mean_len_A": round(statistics.mean(la), 1) if la else None,
                    "mean_len_B": round(statistics.mean(lb), 1) if lb else None,
                    "domains": dict(sorted(Counter(re.sub(r"\d+", "", c) for c in cs).items()))}
        out[name] = {"events": len(ev), "eligible_events": len(ok_events), "ingest_failed_events": len(ingest_fail),
                     "missing_identifier_events": len(missing), "missing_identifier_cases": sorted({e["case"] for e in missing}), "cases_eligible_both_directions": desc(elig_both),
                     "cases_excluded_entirely": {**desc(set(excl)), "cases": excl}, "cases_eligible_one_direction": partial}
    out["note"] = "Descriptive only: no test is run. The ingest-failure reason (for example JSON decoding) is not stored per event."
    OUT.mkdir(exist_ok=True)
    (OUT / "attrition.json").write_text(json.dumps(out, indent=1) + "\n")
    return out


def main() -> int:
    r = retest()
    print("== Retest (Table 4 row, 11 vs 14 of 35)")
    print(json.dumps({k: r[k] for k in ("denominators", "agreement", "cases_lost_in_retest", "cases_gained_in_retest", "n_disagreements")}, indent=1))
    print("disagreements:", r["disagreements"])
    a = attrition()
    print("\n== Attrition")
    for k, v in a.items():
        if k != "note":
            print(k, json.dumps(v)[:700])
    return 0


if __name__ == "__main__":
    sys.exit(main())
