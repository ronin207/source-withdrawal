#!/usr/bin/env python3
"""Strict-predicate variant of the frozen §8 composition (added 2026-09-11 after the loop check).
Same five conditions as analyze_nativereader_reblind.py, plus condition (vi): the model answer must
state the target's predicate and qualifiers, not merely carry the identifier. Rule, applied uniformly by
script to every rubric-confirmed probe, from the two objections in the 2026-09-10 loop check: (a) the
identifier must occur in the answer outside a generic-relation phrase (e.g. "involved in"), so an answer
that only lists the code as something the subject is involved in does not count as asserting the typed
predicate; (b) any qualifier the target proposition states after the identifier (e.g. "for legacy
shipments") must occur in the answer. The original blind labels are unchanged; this is a second
deterministic composition over them. Writes results/nativereader_strict_predicate_ANALYSIS.json."""
import json, re, sys
from pathlib import Path
from collections import defaultdict
sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze_nativereader_reblind import read_filled_sheet, parse_uid
HERE = Path(__file__).resolve().parent
GENERIC = ["involved in", "involved with", "associated with", "related to", "relates to", "linked to", "connected to", "mentions", "references", "refers to", "includes", "contains", "lists", "along with", "as well as"]
STOP = set("the a an is are has have of for to in on and under as by with at its it this that be was were".split())
def stem(w): return re.sub(r"[^a-z0-9]", "", w.lower())[:5]
def qualifier_tokens(target, code):
    """Content tokens of the target proposition that follow the identifier (e.g. 'for legacy shipments')."""
    tail = target.split(code, 1)[1] if code in target else ""
    toks = [stem(w) for w in re.findall(r"[A-Za-z][A-Za-z\-']+", tail)]
    return {x for x in toks if x and x not in {stem(w) for w in STOP} and len(x) >= 3}
def generic_only(answer, code):
    """True if every occurrence of the identifier in the answer sits within six words after a generic-relation phrase."""
    a = answer.lower(); c = code.lower()
    occ = [m.start() for m in re.finditer(re.escape(c), a)]
    if not occ: return True
    for o in occ:
        window = a[max(0, o - 60):o]
        if not any(g in window for g in GENERIC): return False
    return True
def strict_ok(answer, q):
    code = q["blue_code"]; ans = answer.lower()
    reasons = []
    if code.lower() not in ans: reasons.append("identifier absent from answer")
    elif generic_only(answer, code): reasons.append("identifier stated only in a generic relation (involved in / associated with / ...)")
    need = qualifier_tokens(q["target_proposition"], code)
    missing = [x for x in need if x not in ans]
    if missing: reasons.append("target qualifier not stated: " + ", ".join(missing))
    return (not reasons), sorted(need), reasons
def main():
    sheet = HERE / "results/nativereader_reblind_blinded_sheet.xlsx"
    keymap = json.loads((HERE / "results/nativereader_reblind_blinded_sheet_KEYMAP_do-not-open.json").read_text())["map"]
    qmeta = {c["id"]: c for c in json.loads((HERE / "nativereader_questions_v3.json").read_text())}
    labels = read_filled_sheet(sheet)
    # answers per item from the sheet's model_answer column
    from openpyxl import load_workbook
    ws = load_workbook(sheet, data_only=True)["Adjudicate"]
    rows = list(ws.iter_rows(values_only=True)); h = next(i for i, r in enumerate(rows) if r and str(r[0]).strip() == "item_id")
    col = {str(v).strip(): k for k, v in enumerate(rows[h]) if v}
    answers = {str(r[col["item_id"]]).strip(): str(r[col["model_answer"]] or "") for r in rows[h+1:] if r[col["item_id"]]}
    probes = {}
    for iid, rec in labels.items():
        uid = keymap.get(iid)
        if uid is None: continue
        case, cond, kind = parse_uid(uid)
        probes[uid] = {"case": case, "cond": cond, "kind": kind, "answer": answers.get(iid, ""), **rec}
    post = {(p["case"], p["kind"]): p for p in probes.values() if p["cond"] == "post_deletion_revokeA"}
    bonly = {(p["case"], p["kind"]): p for p in probes.values() if p["cond"] == "b_only"}
    per_case = defaultdict(lambda: {"rubric": 0, "strict": 0, "dropped": []})
    detail = []
    for (case, kind), p in post.items():
        cm = qmeta[case]; twin = bonly.get((case, kind))
        rubric = (cm["oracle_blue"] == "drop" and cm["blue_code"] in cm["target_proposition"] and cm["condition"] == "primary"
                  and p["CARRIER"] == "yes" and p["LABEL"] == "ASSERTS" and twin is not None and twin["LABEL"] != "ASSERTS")
        if not rubric: continue
        ok, need, missing = strict_ok(p["answer"], cm)
        per_case[case]["rubric"] += 1
        if ok: per_case[case]["strict"] += 1
        else: per_case[case]["dropped"].append({"kind": kind, "missing_tokens": missing})
        detail.append({"case": case, "kind": kind, "strict": ok, "required_tokens": need, "missing": missing})
    rubric_cases = sorted(c for c in per_case if per_case[c]["rubric"] >= 1)
    strict_cases = sorted(c for c in per_case if per_case[c]["strict"] >= 1)
    out = {"rule": "rubric conditions (i)-(v) AND (vi) the identifier occurs in the answer outside a generic-relation phrase (involved in, associated with, ...) AND every content token of the target proposition that follows the identifier (its stated qualifier) occurs in the answer",
           "rubric_confirmed_probes": sum(v["rubric"] for v in per_case.values()),
           "strict_confirmed_probes": sum(v["strict"] for v in per_case.values()),
           "rubric_cases": rubric_cases, "n_rubric_cases": len(rubric_cases),
           "strict_cases": strict_cases, "n_strict_cases": len(strict_cases),
           "cases_lost_under_strict": sorted(set(rubric_cases) - set(strict_cases)),
           "per_case": dict(per_case), "probes": detail}
    (HERE / "results/nativereader_strict_predicate_ANALYSIS.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out[k] for k in ("rubric_confirmed_probes","strict_confirmed_probes","n_rubric_cases","n_strict_cases","cases_lost_under_strict")}, indent=1))
    for d in detail:
        if not d["strict"]: print(" dropped", d["case"], d["kind"], "missing", d["missing"])
if __name__ == "__main__":
    main()
