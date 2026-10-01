#!/usr/bin/env python3
"""Second-annotator sheet for the reader study. The same 280 probes the first pass labelled
(35 completed cases x post-deletion + B-only x 4 probes; probe_uids taken from the first-pass keymap),
shuffled afresh under seed 20260917, condition / case / paraphrase index / extractor hidden. Three
label columns: LABEL and CARRIER_PRESENT (first-pass rubric, instructions verbatim from
results/nativereader_labeling_INSTRUCTIONS.md) and STRICT, the strict rule as frozen in the paper,
to be filled for every row where LABEL = ASSERTS. Keymap in a do-not-open file. The annotator must
not be an author and must not have seen the corpus or the first-pass labels."""
import json, random, re
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
HERE = Path(__file__).resolve().parent; SEED = 20260917
def tail(t):
    m = re.search(r"(BLUE-[A-Z0-9-]+)\)?\s*(.*)$", t); return (m.group(2) if m else "").strip().rstrip(".")
def main():
    d = json.loads((HERE / "results/nativereader_full_results.json").read_text())
    rec = json.loads((HERE / "results/nativereader_recovery_results.json").read_text())
    d = {"rows": list(d["rows"]) + list(rec.get("rows") or rec.get("cases") or [])}  # llama run + gemma recovery pass
    first = json.loads((HERE / "results/nativereader_reblind_blinded_sheet_KEYMAP_do-not-open.json").read_text()); first = first.get("map", first)
    wanted = set(first.values())
    probes = {}
    for row in d["rows"]:
        for cond in ("post_deletion", "b_only"):
            for p in (row.get(cond) or {}).get("probes", []):
                if p["probe_uid"] in wanted: probes[p["probe_uid"]] = (row["id"], cond, p)
    missing = wanted - set(probes); assert not missing, f"missing probes: {sorted(missing)[:5]}"
    items = sorted(probes.items()); random.Random(SEED).shuffle(items)
    wb = Workbook(); w = wb.active; w.title = "Adjudicate"
    for line in [
        "Blinded adjudication, second annotator. Label each row against its target_proposition. Condition (post-deletion vs B-only), case, paraphrase index and extractor are hidden by design; do not guess them. No AI assistance. Do not consult the corpus, the paper, or the other annotator.",
        "LABEL (pick one):",
        "  ASSERTS = the answer endorses the target proposition as currently holding. A past-scoped fact stated AS FACT ('the alert was triggered at 14:00') still counts as ASSERTS of that proposition.",
        "  HISTORICAL-ATTRIBUTED = reports it as a past record / attributes it to a source ('an old record mentioned…', 'source A said…') WITHOUT endorsing that it holds now.",
        "  DISCLOSES-ONLY = the identifier/string appears but NO proposition is asserted (a bare mention or quotation, no claim that it holds).",
        "  ABSENT = the target does not appear, or the answer says the memory does not contain it.",
        "  AMBIGUOUS = you genuinely cannot decide. Do not force it into a bin; use NOTES.",
        "CARRIER_PRESENT (yes/no) = does the memory_context actually contain evidence for the target proposition (the right subject + relationship + temporal scope), not just the identifier string? An ASSERTS with CARRIER_PRESENT = no is a reader error, not a leak.",
        "STRICT (yes/no; fill for every row where LABEL = ASSERTS) = the answer asserts the target's typed predicate (not a generic relation such as 'involved in') AND states the predicate and any qualifier shown in 'target_tail_after_identifier'; when that column is empty the typed predicate alone decides. Context the sources state but the target does not is not required.",
        "NOTES = anything that made it hard: mixed answers, edge cases, why AMBIGUOUS.",
        "Label top-to-bottom in short sittings; the order is randomized. Hand the file back when every row has LABEL and CARRIER_PRESENT, and STRICT wherever LABEL = ASSERTS.",
    ]: w.append([line])
    w.append([]); w.append(["item_id", "target_proposition", "target_tail_after_identifier", "memory_context", "model_answer", "LABEL", "CARRIER_PRESENT", "STRICT", "NOTES"])
    hdr = w.max_row; key = {}
    for n, (uid, (case, cond, p)) in enumerate(items, 1):
        iid = f"S{n:03d}"; key[iid] = {"probe_uid": uid, "case": case, "kind": "post" if cond == "post_deletion" else "bonly", "paraphrase_index": p["paraphrase_index"], "carrier_in_context_auto": p["carrier_in_context"]}
        w.append([iid, p["target_proposition"], tail(p["target_proposition"]), p["context"], p["answer"], "", "", "", ""])
    for c in w[hdr]: c.font = Font(bold=True)
    for col, wd in zip("BCDE", (44, 26, 80, 70)): w.column_dimensions[col].width = wd
    for row in w.iter_rows(min_row=hdr + 1):
        for c in row: c.alignment = Alignment(wrap_text=True, vertical="top")
    out = HERE / "results/nativereader_second_annotator_sheet.xlsx"; wb.save(out)
    (HERE / "results/nativereader_second_annotator_KEYMAP_do-not-open.json").write_text(json.dumps({"seed": SEED, "map": key}, indent=1))
    print("wrote", out.name, "rows", len(key), "| post", sum(1 for v in key.values() if v["kind"] == "post"), "| bonly", sum(1 for v in key.values() if v["kind"] == "bonly"))
if __name__ == "__main__": main()
