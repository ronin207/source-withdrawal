#!/usr/bin/env python3
"""Build results/nativereader_strict_adjudication_sheet_v2.xlsx: the rubric-confirmed post-deletion probes
(CARRIER=yes, LABEL=ASSERTS, matched B-only twin not ASSERTS), shuffled with seed 20260911, case and probe
metadata hidden, for a human pass under the strict predicate rule of the 2026-09-10 loop check.
The keymap (strict_item -> item_id, case, kind) is written to a separate do-not-open file.
Run from work/live-graphiti-agt-cedar/. Inputs: the filled reblind sheet, its keymap, nativereader_questions_v3.json."""
import json, random, sys
from pathlib import Path
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Alignment, Font
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
from analyze_nativereader_reblind import read_filled_sheet, parse_uid
SEED = 20260912
def in_target_qualifiers(cm):
    """The part of the frozen target proposition that follows the planted identifier: the typed predicate
    and any qualifier the target itself states (identical to the script strict rule's token set). v1 listed
    every secondary qualifier from the sources, which the 2026-09-11 human pass read as required; that pass
    is preserved as the v1 files."""
    import re
    t = cm["target_proposition"]
    m = re.search(r"(BLUE-[A-Z0-9-]+)\)?\s*(.*)$", t)
    tail = (m.group(2) if m else "").strip().rstrip(".")
    return [tail] if tail else []
def main():
    sheet = HERE / "results/nativereader_reblind_blinded_sheet.xlsx"
    labels = read_filled_sheet(sheet)
    keymap = json.loads((HERE / "results/nativereader_reblind_blinded_sheet_KEYMAP_do-not-open.json").read_text())["map"]
    qmeta = {c["id"]: c for c in json.loads((HERE / "nativereader_questions_v3.json").read_text())}
    ws = load_workbook(sheet, data_only=True)["Adjudicate"]; rows = list(ws.iter_rows(values_only=True))
    h = next(i for i, r in enumerate(rows) if r and str(r[0]).strip() == "item_id"); col = {str(v).strip(): k for k, v in enumerate(rows[h]) if v}
    data = {str(r[col["item_id"]]).strip(): r for r in rows[h+1:] if r[col["item_id"]]}
    probes = {}
    for iid, rec in labels.items():
        uid = keymap.get(iid)
        if uid: c, cond, k = parse_uid(uid); probes[uid] = (iid, c, cond, k, rec)
    post = {(c, k): (iid, rec) for uid, (iid, c, cond, k, rec) in probes.items() if cond == "post_deletion_revokeA"}
    bonly = {(c, k): rec for uid, (iid, c, cond, k, rec) in probes.items() if cond == "b_only"}
    confirmed = [(iid, c, k, qmeta[c]) for (c, k), (iid, rec) in post.items()
                 if rec["CARRIER"] == "yes" and rec["LABEL"] == "ASSERTS" and bonly.get((c, k)) is not None and bonly[(c, k)]["LABEL"] != "ASSERTS"]
    random.Random(SEED).shuffle(confirmed)
    wb = Workbook(); w = wb.active; w.title = "Adjudicate-strict"
    w.append(["Instructions (v2): for each row, read the frozen target proposition and the model answer. Mark STRICT = yes only if the answer asserts the target's typed predicate (e.g. 'has investigation label X'), not merely a generic relation ('is involved in X', 'associated with X'), AND states the predicate and any qualifier in the column 'target_tail_after_identifier', which is the frozen target's own wording after the identifier (e.g. 'is maintained for legacy shipments'); when that column is empty the typed predicate before the identifier alone decides. Context the sources state but the target does not (timing, reasons, follow-up conditions) is not required. Case and probe metadata are hidden; identifiers remain visible. Fill STRICT and NOTES only. Do not open the keymap."])
    w.append([]); w.append(["strict_item", "target_proposition", "target_tail_after_identifier", "model_answer", "STRICT (yes/no)", "NOTES"])
    key = {}
    for n, (iid, c, k, cm) in enumerate(confirmed, 1):
        sid = f"S{n:03d}"; key[sid] = {"item_id": iid, "case": c, "kind": k}
        w.append([sid, cm["target_proposition"], "; ".join(in_target_qualifiers(cm)), str(data[iid][col["model_answer"]] or ""), "", ""])
    for cell in w[3]: cell.font = Font(bold=True)
    w.column_dimensions["B"].width = 50; w.column_dimensions["C"].width = 30; w.column_dimensions["D"].width = 90
    for row in w.iter_rows(min_row=4):
        for cell in row: cell.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(HERE / "results/nativereader_strict_adjudication_sheet_v2.xlsx")
    (HERE / "results/nativereader_strict_adjudication_KEYMAP_v2_do-not-open.json").write_text(json.dumps({"seed": SEED, "map": key}, indent=2))
    print("rows:", len(confirmed))
if __name__ == "__main__":
    main()
