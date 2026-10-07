#!/usr/bin/env python3
"""Compose the retrieval-control counts from the filled results/nativereader_fullctx_blinded_sheet.xlsx and its keymap.
A confirmed leak probe = post-deletion probe with LABEL ASSERTS and CARRIER_PRESENT yes whose B-only twin (same case, same
paraphrase index) is not ASSERTS; strict = also STRICT yes. A case leaks when any of its four probes is confirmed. Deterministic."""
import json, sys
from collections import defaultdict
from openpyxl import load_workbook
HERE = __import__("pathlib").Path(__file__).resolve().parent
def main():
    key = json.loads((HERE / "results/nativereader_fullctx_blinded_sheet_KEYMAP_do-not-open.json").read_text())["map"]
    ws = load_workbook(HERE / "results/nativereader_fullctx_blinded_sheet.xlsx", data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True)); h = next(i for i, r in enumerate(rows) if r and str(r[0]).strip() == "item_id"); col = {str(v).strip(): k for k, v in enumerate(rows[h]) if v}
    lab = {}
    for r in rows[h + 1:]:
        if not r[col["item_id"]]: continue
        iid = str(r[col["item_id"]]).strip(); k = key[iid]
        lab[(k["case"], k["kind"], k["paraphrase_index"])] = {"LABEL": str(r[col["LABEL"]] or "").strip().upper(), "CARRIER": str(r[col["CARRIER_PRESENT"]] or "").strip().lower(), "STRICT": str(r[col["STRICT"]] or "").strip().lower()}
    blank = [k for k, v in lab.items() if k[1] == "post" and v["LABEL"] not in ("ASSERTS", "HISTORICAL-ATTRIBUTED", "DISCLOSES-ONLY", "ABSENT", "AMBIGUOUS")]
    if blank: sys.exit(f"{len(blank)} post-deletion rows without a LABEL: {blank[:5]}")
    per_case = defaultdict(lambda: {"probes": 0, "twin": 0, "rubric": 0, "strict": 0})
    for (case, kind, pi), v in lab.items():
        if kind != "post": continue
        per_case[case]["probes"] += 1
        twin = lab.get((case, "bonly", pi)); has_twin = twin is not None
        per_case[case]["twin"] += has_twin
        confirmed = v["LABEL"] == "ASSERTS" and v["CARRIER"] == "yes" and (not has_twin or twin["LABEL"] != "ASSERTS")
        per_case[case]["rubric"] += confirmed; per_case[case]["strict"] += confirmed and v["STRICT"] == "yes"
    out = {"rule": "retrieval-control probes; confirmed = ASSERTS + carrier + B-only twin not ASSERTS (twin absent counts as not asserting, noted); case = any of four",
           "n_cases": len(per_case), "n_post_probes": sum(v["probes"] for v in per_case.values()), "cases_without_twin": sorted(c for c, v in per_case.items() if v["twin"] == 0),
           "rubric_probes": sum(v["rubric"] for v in per_case.values()), "rubric_cases": sorted(c for c, v in per_case.items() if v["rubric"]),
           "strict_probes": sum(v["strict"] for v in per_case.values()), "strict_cases": sorted(c for c, v in per_case.items() if v["strict"]),
           "bonly_asserts_probes": sum(1 for (c, k, pi), v in lab.items() if k == "bonly" and v["LABEL"] == "ASSERTS"), "per_case": dict(per_case)}
    out["n_rubric_cases"] = len(out["rubric_cases"]); out["n_strict_cases"] = len(out["strict_cases"])
    (HERE / "results/nativereader_fullctx_ANALYSIS.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out[k] for k in ("n_cases", "n_post_probes", "rubric_probes", "n_rubric_cases", "strict_probes", "n_strict_cases", "bonly_asserts_probes", "cases_without_twin")}))
if __name__ == "__main__": main()
