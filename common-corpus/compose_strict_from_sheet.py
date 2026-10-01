#!/usr/bin/env python3
"""Compose the human strict-rule counts from the filled results/nativereader_strict_adjudication_sheet.xlsx
(STRICT column yes/no) using its keymap. Prints confirmed probes and cases under the human strict rule and
writes results/nativereader_strict_human_ANALYSIS.json. Deterministic; no judgment of its own."""
import json, sys
from pathlib import Path
from collections import defaultdict
from openpyxl import load_workbook
HERE = Path(__file__).resolve().parent
def main():
    key = json.loads((HERE / (sys.argv[2] if len(sys.argv) > 2 else "results/nativereader_strict_adjudication_KEYMAP_do-not-open.json")).read_text())["map"]
    ws = load_workbook(HERE / (sys.argv[1] if len(sys.argv) > 1 else "results/nativereader_strict_adjudication_sheet.xlsx"), data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True)); h = next(i for i, r in enumerate(rows) if r and str(r[0]).strip() == "strict_item")
    col = {str(v).strip(): k for k, v in enumerate(rows[h]) if v}
    per_case = defaultdict(lambda: {"probes": 0, "strict_yes": 0}); blank = []
    for r in rows[h+1:]:
        sid = r[col["strict_item"]]
        if not sid: continue
        v = str(r[col["STRICT (yes/no)"]] or "").strip().lower()
        if v not in ("yes", "no"): blank.append(sid); continue
        c = key[str(sid)]["case"]; per_case[c]["probes"] += 1; per_case[c]["strict_yes"] += (v == "yes")
    if blank: sys.exit(f"{len(blank)} rows without a yes/no STRICT label: {blank[:10]}")
    out = {"rule": "human strict-rule adjudication over the rubric-confirmed probes; case with >=1 STRICT=yes probe counts",
           "strict_confirmed_probes": sum(v["strict_yes"] for v in per_case.values()),
           "rubric_confirmed_probes": sum(v["probes"] for v in per_case.values()),
           "strict_cases": sorted(c for c, v in per_case.items() if v["strict_yes"] >= 1),
           "rubric_cases": sorted(per_case), "per_case": dict(per_case)}
    out["n_strict_cases"] = len(out["strict_cases"]); out["n_rubric_cases"] = len(out["rubric_cases"])
    (HERE / (sys.argv[3] if len(sys.argv) > 3 else "results/nativereader_strict_human_ANALYSIS.json")).write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out[k] for k in ("strict_confirmed_probes", "rubric_confirmed_probes", "n_strict_cases", "n_rubric_cases")}))
if __name__ == "__main__":
    main()
