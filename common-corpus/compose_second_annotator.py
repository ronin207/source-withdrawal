#!/usr/bin/env python3
"""Compose the second-annotator results and the agreement with the first pass. Inputs: the filled
results/nativereader_second_annotator_sheet.xlsx + its keymap; the first pass = the filled
results/nativereader_reblind_blinded_sheet.xlsx + its keymap (LABEL, CARRIER_PRESENT on all 280) and
the strict pass results/nativereader_strict_adjudication_sheet_v2.xlsx + KEYMAP_v2 (STRICT on the 45
first-pass confirmed probes; probes the first pass did not confirm carry no STRICT label).
Outputs per-probe agreement, Cohen's kappa on ASSERTS and on CARRIER, confirmed-leak counts under
each annotator alone (rubric and strict), the intersection, and the disagreement list for
adjudication. Deterministic; no label is changed here."""
import json, sys
from collections import defaultdict
from openpyxl import load_workbook
from pathlib import Path
HERE = Path(__file__).resolve().parent
def read_sheet(xlsx, keymap, id_col="item_id", uid_of=None):
    key = json.loads((HERE / keymap).read_text()); key = key.get("map", key)
    ws = load_workbook(HERE / xlsx, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True)); h = next(i for i, r in enumerate(rows) if r and str(r[0]).strip() == id_col)
    norm = lambda v: str(v).strip().split(" (")[0]  # 'STRICT (yes/no)' -> 'STRICT'
    col = {norm(v): k for k, v in enumerate(rows[h]) if v}
    out = {}
    for r in rows[h + 1:]:
        if not r[col[id_col]]: continue
        k = key[str(r[col[id_col]]).strip()]; uid = uid_of(k) if uid_of else (k if isinstance(k, str) else k["probe_uid"])
        out[uid] = {c: str(r[col[c]] or "").strip() for c in col if c not in (id_col,)}
    return out
def kappa(pairs):
    n = len(pairs); po = sum(a == b for a, b in pairs) / n
    pa = sum(a for a, _ in pairs) / n; pb = sum(b for _, b in pairs) / n; pe = pa * pb + (1 - pa) * (1 - pb)
    return po, (po - pe) / (1 - pe) if pe < 1 else float("nan")
def main():
    second = read_sheet("results/nativereader_second_annotator_sheet.xlsx", "results/nativereader_second_annotator_KEYMAP_do-not-open.json")
    first = read_sheet("results/nativereader_reblind_blinded_sheet.xlsx", "results/nativereader_reblind_blinded_sheet_KEYMAP_do-not-open.json")
    reblind_key = json.loads((HERE / "results/nativereader_reblind_blinded_sheet_KEYMAP_do-not-open.json").read_text()); reblind_key = reblind_key.get("map", reblind_key)
    strict1 = read_sheet("results/nativereader_strict_adjudication_sheet_v2.xlsx", "results/nativereader_strict_adjudication_KEYMAP_v2_do-not-open.json", id_col="strict_item", uid_of=lambda k: reblind_key[k["item_id"]])
    uids = sorted(second); missing = [u for u in uids if not second[u].get("LABEL")]
    if missing: sys.exit(f"{len(missing)} rows without LABEL, e.g. {missing[:5]}")
    def parse(uid): case, kind, rest = uid.split("__"); return case, kind, rest
    A = lambda v: v.get("LABEL", "").upper() == "ASSERTS"; C = lambda v: v.get("CARRIER_PRESENT", "").lower() == "yes"
    po_l, k_l = kappa([(A(first[u]), A(second[u])) for u in uids]); po_c, k_c = kappa([(C(first[u]), C(second[u])) for u in uids])
    def confirmed(lab, strict_from, use_strict):
        per = defaultdict(lambda: {"rubric": 0, "strict": 0})
        for u in uids:
            case, kind, rest = parse(u)
            if not kind.startswith("post_deletion"): continue
            twin = lab.get(f"{case}__b_only__{rest}"); ok = A(lab[u]) and C(lab[u]) and (twin is None or not A(twin))
            per[case]["rubric"] += ok
            s = (strict_from.get(u) or {}).get("STRICT", "").lower() == "yes"
            per[case]["strict"] += ok and s
        return per
    p1 = confirmed(first, strict1, True); p2 = confirmed(second, second, True)
    c1r = {c for c, v in p1.items() if v["rubric"]}; c1s = {c for c, v in p1.items() if v["strict"]}; c2r = {c for c, v in p2.items() if v["rubric"]}; c2s = {c for c, v in p2.items() if v["strict"]}
    disagree = [{"probe_uid": u, "first": first[u], "second": {k: second[u][k] for k in ("LABEL", "CARRIER_PRESENT", "STRICT", "NOTES")}} for u in uids if A(first[u]) != A(second[u]) or C(first[u]) != C(second[u])]
    out = {"n_probes": len(uids), "agreement_ASSERTS": {"percent": round(100 * po_l, 1), "kappa": round(k_l, 3)}, "agreement_CARRIER": {"percent": round(100 * po_c, 1), "kappa": round(k_c, 3)},
           "first_pass": {"rubric_probes": sum(v["rubric"] for v in p1.values()), "rubric_cases": sorted(c1r), "strict_probes": sum(v["strict"] for v in p1.values()), "strict_cases": sorted(c1s)},
           "second_annotator": {"rubric_probes": sum(v["rubric"] for v in p2.values()), "rubric_cases": sorted(c2r), "strict_probes": sum(v["strict"] for v in p2.values()), "strict_cases": sorted(c2s)},
           "both_strict_cases": sorted(c1s & c2s), "either_strict_cases": sorted(c1s | c2s), "bonly_asserts_second": sum(1 for u in uids if parse(u)[1] == "b_only" and A(second[u])),
           "n_disagreements": len(disagree), "disagreements_for_adjudication": disagree}
    (HERE / "results/nativereader_second_annotator_ANALYSIS.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: v for k, v in out.items() if k != "disagreements_for_adjudication"}, indent=1))
if __name__ == "__main__": main()
