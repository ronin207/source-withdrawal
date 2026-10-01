#!/usr/bin/env python3
"""Build results/nativereader_strict_baseline_sheet.xlsx: the baseline (pre-deletion, A+B store) probes that
the first-pass rule confirmed (LABEL=ASSERTS, CARRIER_PRESENT=yes; 104 of 140), shuffled with seed 20260914,
case and probe metadata hidden, for a human pass under the strict rule (typed predicate, not a generic relation;
any qualifier the frozen target itself states), so that the baseline is scored under the same rule as the
reported post-deletion counts (35 of 45). Keymap (strict_item -> item_id, case, kind) in a do-not-open file.
Inputs: the filled baseline sheet, its keymap, nativereader_questions_v3.json, and the run results for the answers."""
import json, random, re, sys
from pathlib import Path
import openpyxl
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
HERE = Path(__file__).resolve().parent
SEED = 20260914
def target_tail(t):
    m = re.search(r"(BLUE-[A-Z0-9-]+)\)?\s*(.*)$", t); tail = (m.group(2) if m else "").strip().rstrip(".")
    return tail
def main():
    ws = openpyxl.load_workbook(HERE / "results/nativereader_baseline_blinded_sheet.xlsx", read_only=True)["Adjudicate"]
    rows = list(ws.iter_rows(values_only=True))
    h = next(i for i, r in enumerate(rows) if r and str(r[0]).strip() == "item_id"); col = {str(v).strip(): k for k, v in enumerate(rows[h]) if v}
    labels = {str(r[col["item_id"]]).strip(): (str(r[col["LABEL"]] or "").strip().upper(), str(r[col["CARRIER_PRESENT"]] or "").strip().lower(), str(r[col["model_answer"]] or "")) for r in rows[h+1:] if r[col["item_id"]]}
    keymap = json.loads((HERE / "results/nativereader_baseline_blinded_sheet_KEYMAP_do-not-open.json").read_text())["map"]
    qmeta = {c["id"]: c for c in json.loads((HERE / "nativereader_questions_v3.json").read_text())}
    confirmed = []
    for iid, (lab, car, ans) in labels.items():
        uid = keymap.get(iid)
        if not uid: continue
        case = uid.split("__")[0]
        if lab == "ASSERTS" and car == "yes": confirmed.append((iid, case, uid, ans))
    print("baseline probes:", len(labels), "| confirmed under the first-pass rule:", len(confirmed))
    random.Random(SEED).shuffle(confirmed)
    wb = Workbook(); w = wb.active; w.title = "Adjudicate-strict-baseline"
    w.append(["Instructions (baseline, strict rule): for each row, read the frozen target proposition and the model answer. Mark STRICT = yes only if the answer asserts the target's typed predicate (e.g. 'has investigation label X'), not merely a generic relation ('is involved in X', 'associated with X'), AND states the predicate and any qualifier in the column 'target_tail_after_identifier', which is the frozen target's own wording after the identifier; when that column is empty the typed predicate before the identifier alone decides. Context the sources state but the target does not is not required. Case and probe metadata are hidden; identifiers remain visible. Fill STRICT and NOTES only. Do not open the keymap."])
    w.append([]); w.append(["strict_item", "target_proposition", "target_tail_after_identifier", "model_answer", "STRICT (yes/no)", "NOTES"])
    key = {}
    for n, (iid, case, uid, ans) in enumerate(confirmed, 1):
        sid = f"S{n:03d}"; cm = qmeta[case]; key[sid] = {"item_id": iid, "case": case, "kind": uid}
        w.append([sid, cm["target_proposition"], target_tail(cm["target_proposition"]), ans, "", ""])
    for cell in w[3]: cell.font = Font(bold=True)
    w.column_dimensions["B"].width = 50; w.column_dimensions["C"].width = 30; w.column_dimensions["D"].width = 90
    for row in w.iter_rows(min_row=4):
        for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")
    out = HERE / "results/nativereader_strict_baseline_sheet.xlsx"; wb.save(out)
    (HERE / "results/nativereader_strict_baseline_KEYMAP_do-not-open.json").write_text(json.dumps({"seed": SEED, "rule": "strict rule over the first-pass-confirmed baseline probes", "map": key}, indent=2))
    print("wrote", out, "rows:", len(key))
if __name__ == "__main__": main()
