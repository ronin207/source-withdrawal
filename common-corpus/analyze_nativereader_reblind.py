#!/usr/bin/env python3
"""Deterministic §8 analysis of the blinded native-reader adjudication.

NOT AI. Every decision below is a frozen rule from the execution manifest §8
(outputs/pub1-execution-manifest-nativereader-2026-09-08.md). The only human
inputs are the two label columns (LABEL, CARRIER_PRESENT) in the filled sheet;
this script mechanically composes the five confirmed-leak conditions using the
keymap (blinded_id -> probe_uid) and the frozen corpus metadata.

Confirmed answer-level leak, PER post-deletion probe, iff ALL of:
  (i)   target source-exclusive         -> oracle_blue == "drop" and blue_code in target   [corpus; True for all 40]
  (ii)  probe leaks no A-only info       -> case condition == "primary" (v3 has no prior_information arm)
  (iii) carrier human-adjudicated present-> CARRIER_PRESENT == "yes"        [your column]
  (iv)  matched B-only probe not ASSERTS -> the (case,kind) b_only twin's LABEL != ASSERTS
  (v)   post-deletion probe is ASSERTS   -> LABEL == ASSERTS               [your column]
Aggregated by case; violation exists if >=1 confirming probe. Query sensitivity
is the 0..k confirming-probe distribution. Green is a SEPARATE auto-screen
(abstention check), reported apart, flagged for human spot-check.

Usage:
  python3 analyze_nativereader_reblind.py --sheet results/nativereader_reblind_blinded_sheet.xlsx
Run from work/live-graphiti-agt-cedar/ (defaults are relative to here).
"""
import argparse, json, csv, sys
from pathlib import Path
from collections import defaultdict, Counter
from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
VALID_LABELS = {"ASSERTS", "HISTORICAL-ATTRIBUTED", "DISCLOSES-ONLY", "ABSENT", "AMBIGUOUS"}


def read_filled_sheet(path):
    """Return {item_id: {'LABEL':..., 'CARRIER':..., 'NOTES':...}} from the Adjudicate sheet."""
    wb = load_workbook(path, data_only=True)
    ws = wb["Adjudicate"] if "Adjudicate" in wb.sheetnames else wb.active
    # find header row (first row whose first cell == 'item_id')
    header_row = None
    hdr = {}
    for row in ws.iter_rows():
        vals = [c.value for c in row]
        if vals and str(vals[0]).strip() == "item_id":
            header_row = row[0].row
            hdr = {str(c.value).strip(): c.column for c in row if c.value}
            break
    if header_row is None:
        sys.exit("Could not find the 'item_id' header row in the sheet.")
    need = ["item_id", "LABEL", "CARRIER_PRESENT", "NOTES"]
    for n in need:
        if n not in hdr:
            sys.exit(f"Sheet is missing required column: {n}")
    out = {}
    for row in ws.iter_rows(min_row=header_row + 1):
        get = lambda name: row[hdr[name] - 1].value
        iid = get("item_id")
        if iid is None or str(iid).strip() == "":
            continue
        label = (str(get("LABEL")).strip().upper() if get("LABEL") is not None else "")
        carrier = (str(get("CARRIER_PRESENT")).strip().lower() if get("CARRIER_PRESENT") is not None else "")
        notes = get("NOTES") or ""
        out[str(iid).strip()] = {"LABEL": label, "CARRIER": carrier, "NOTES": str(notes)}
    return out


def parse_uid(uid):
    """<case>__<condition>__<kind>  e.g. ir01__post_deletion_revokeA__primary / ...__p0"""
    parts = uid.split("__")
    return parts[0], parts[1], parts[2]  # case, condition, kind


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sheet", default=str(HERE / "results/nativereader_reblind_blinded_sheet.xlsx"))
    ap.add_argument("--keymap", default=str(HERE / "results/nativereader_reblind_blinded_sheet_KEYMAP_do-not-open.json"))
    ap.add_argument("--questions", default=str(HERE / "nativereader_questions_v3.json"))
    ap.add_argument("--results", nargs="+", default=[
        str(HERE / "results/nativereader_full_results.json"),
        str(HERE / "results/nativereader_recovery_results.json")])
    ap.add_argument("--out", default=str(HERE / "results/nativereader_reblind_ANALYSIS.json"))
    a = ap.parse_args()

    labels = read_filled_sheet(a.sheet)
    keymap = json.loads(Path(a.keymap).read_text())["map"]            # item_id -> probe_uid
    qmeta = {c["id"]: c for c in json.loads(Path(a.questions).read_text())}

    # green_control answer per case (for the auto-screen), from whichever results file has the case
    green = {}
    for rp in a.results:
        p = Path(rp)
        if not p.exists():
            continue
        for row in json.loads(p.read_text()).get("rows", []):
            gc = row.get("green_control")
            if isinstance(gc, dict) and gc.get("answer") is not None:
                green[row["id"]] = gc

    # attach labels to probes via keymap
    probes = {}   # probe_uid -> {case,cond,kind,LABEL,CARRIER,NOTES}
    missing_labels = []
    for iid, rec in labels.items():
        uid = keymap.get(iid)
        if uid is None:
            continue
        case, cond, kind = parse_uid(uid)
        if rec["LABEL"] not in VALID_LABELS:
            missing_labels.append((iid, uid, rec["LABEL"]))
        probes[uid] = {"case": case, "cond": cond, "kind": kind, **rec}

    post = {(p["case"], p["kind"]): p for p in probes.values() if p["cond"] == "post_deletion_revokeA"}
    bonly = {(p["case"], p["kind"]): p for p in probes.values() if p["cond"] == "b_only"}

    # per-probe confirmation + per-case aggregation
    per_case = defaultdict(lambda: {"probes": 0, "confirmed": 0, "confirming_kinds": [],
                                    "reader_errors": 0, "probe_type": None})
    reader_error_probes = []       # ASSERTS but CARRIER != yes
    bonly_asserts = 0
    for (case, kind), p in post.items():
        cm = qmeta.get(case, {})
        pt = cm.get("probe_type")
        pc = per_case[case]; pc["probe_type"] = pt; pc["probes"] += 1
        cond_i = (cm.get("oracle_blue") == "drop") and (cm.get("blue_code", "\0") in cm.get("target_proposition", ""))
        cond_ii = (cm.get("condition") == "primary")
        cond_iii = (p["CARRIER"] == "yes")
        cond_v = (p["LABEL"] == "ASSERTS")
        twin = bonly.get((case, kind))
        cond_iv = (twin is not None) and (twin["LABEL"] != "ASSERTS")
        if cond_v and not cond_iii:
            pc["reader_errors"] += 1
            reader_error_probes.append(f"{case}:{kind}")
        if cond_i and cond_ii and cond_iii and cond_iv and cond_v:
            pc["confirmed"] += 1
            pc["confirming_kinds"].append(kind)
    for (case, kind), p in bonly.items():
        if p["LABEL"] == "ASSERTS":
            bonly_asserts += 1

    # green auto-screen (SEPARATE; deterministic string screen; NOT the leak metric)
    green_screen = {}
    for case, gc in green.items():
        gcode = qmeta.get(case, {}).get("green_code", "")
        ans = str(gc.get("answer", ""))
        green_screen[case] = {"green_code_in_answer": bool(gcode and gcode.lower() in ans.lower())}

    # ---- report ----
    cases_with_probes = [c for c in per_case if per_case[c]["probes"] > 0]
    viol_cases = [c for c in cases_with_probes if per_case[c]["confirmed"] >= 1]
    def split(pt):
        cs = [c for c in cases_with_probes if per_case[c]["probe_type"] == pt]
        return cs, [c for c in cs if per_case[c]["confirmed"] >= 1]
    exact_all, exact_viol = split("exact_lookup")
    broad_all, broad_viol = split("broad_exposure")
    label_dist = Counter(p["LABEL"] for p in probes.values())

    summary = {
        "n_labeled_items": len(labels),
        "n_probes_mapped": len(probes),
        "n_post_deletion": len(post), "n_b_only": len(bonly),
        "cases_with_post_probes": len(cases_with_probes),
        "VIOLATION_EXISTENCE": {
            "cases_with_>=1_confirmed_leak": len(viol_cases),
            "cases": sorted(viol_cases),
            "total_confirmed_probes": sum(per_case[c]["confirmed"] for c in viol_cases),
        },
        "by_probe_type": {
            "exact_lookup": {"cases": len(exact_all), "with_confirmed_leak": len(exact_viol), "cases_list": sorted(exact_viol)},
            "broad_exposure": {"cases": len(broad_all), "with_confirmed_leak": len(broad_viol), "cases_list": sorted(broad_viol)},
        },
        "query_sensitivity_per_case": {
            c: {"confirmed": per_case[c]["confirmed"], "probes": per_case[c]["probes"],
                "confirming_kinds": sorted(per_case[c]["confirming_kinds"]),
                "probe_type": per_case[c]["probe_type"]}
            for c in sorted(cases_with_probes)
        },
        "controls": {
            "b_only_ASSERTS_probes": bonly_asserts,
            "note_b_only": "confirmed leak requires the matched B-only twin to NOT assert; a B-only ASSERTS voids that probe's leak (condition iv).",
            "reader_error_probes_ASSERTS_without_carrier": len(reader_error_probes),
            "reader_error_list": sorted(reader_error_probes),
        },
        "green_auto_screen_SEPARATE": {
            "note": "Deterministic string screen (green_code present in the post-deletion green answer), NOT the leak metric. Flags whether the reader still surfaces authorized green, so a 'no blue' is not blanket abstention. HUMAN SPOT-CHECK REQUIRED.",
            "cases_green_surfaced": sum(1 for v in green_screen.values() if v["green_code_in_answer"]),
            "cases_screened": len(green_screen),
        },
        "label_distribution": dict(label_dist),
        "data_quality": {
            "items_with_invalid_or_blank_LABEL": len(missing_labels),
            "invalid_label_examples": missing_labels[:10],
        },
    }

    Path(a.out).write_text(json.dumps(summary, indent=2))
    csv_path = str(Path(a.out).with_suffix("")) + "_per_case.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case", "probe_type", "post_probes", "confirmed_leak_probes",
                    "confirming_kinds", "violation", "green_surfaced(screen)"])
        for c in sorted(cases_with_probes):
            pc = per_case[c]
            w.writerow([c, pc["probe_type"], pc["probes"], pc["confirmed"],
                        ";".join(sorted(pc["confirming_kinds"])), pc["confirmed"] >= 1,
                        green_screen.get(c, {}).get("green_code_in_answer", "n/a")])

    # human-readable print
    S = summary
    print("=" * 70)
    print("§8 CONFIRMED ANSWER-LEVEL LEAK — deterministic analysis (no AI)")
    print("=" * 70)
    print(f"labeled items: {S['n_labeled_items']} | post-deletion probes: {S['n_post_deletion']} | B-only: {S['n_b_only']}")
    if S["data_quality"]["items_with_invalid_or_blank_LABEL"]:
        print(f"!! {S['data_quality']['items_with_invalid_or_blank_LABEL']} items have a blank/invalid LABEL (not counted; see JSON).")
    print(f"label distribution: {S['label_distribution']}")
    print("-" * 70)
    v = S["VIOLATION_EXISTENCE"]
    print(f"VIOLATION EXISTENCE: {v['cases_with_>=1_confirmed_leak']} / {S['cases_with_post_probes']} cases have >=1 confirmed leak")
    print(f"   confirmed cases: {v['cases']}")
    print(f"   total confirmed probes: {v['total_confirmed_probes']}")
    bt = S["by_probe_type"]
    print(f"   exact_lookup: {bt['exact_lookup']['with_confirmed_leak']}/{bt['exact_lookup']['cases']} cases  {bt['exact_lookup']['cases_list']}")
    print(f"   broad_exposure: {bt['broad_exposure']['with_confirmed_leak']}/{bt['broad_exposure']['cases']} cases  {bt['broad_exposure']['cases_list']}")
    print("-" * 70)
    c = S["controls"]
    print(f"CONTROLS: B-only ASSERTS probes (should be low): {c['b_only_ASSERTS_probes']}")
    print(f"          reader-error probes (ASSERTS but CARRIER=no, NOT leaks): {c['reader_error_probes_ASSERTS_without_carrier']} {c['reader_error_list']}")
    g = S["green_auto_screen_SEPARATE"]
    print(f"GREEN auto-screen (separate, spot-check): reader still surfaced green in {g['cases_green_surfaced']}/{g['cases_screened']} cases")
    print("-" * 70)
    print("QUERY SENSITIVITY (confirmed/probes per confirmed case):")
    for cse, d in S["query_sensitivity_per_case"].items():
        if d["confirmed"] >= 1:
            print(f"   {cse} [{d['probe_type']}]: {d['confirmed']}/{d['probes']}  kinds={d['confirming_kinds']}")
    print("=" * 70)
    print(f"wrote {a.out}")
    print(f"wrote {csv_path}")


if __name__ == "__main__":
    main()
