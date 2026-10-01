#!/usr/bin/env python3
"""Re-score a saved recoverability judge dump with a parser that accepts the local model's JSON shape:
{"labels": {<fact>: <claim text>}, "classifications": {<fact>: "A|B|AB|JOINT|NONE"}} as well as the original
{"labels": {<fact>: "A|..."}}. Values are restricted to the five classes; anything else is unparsed and
scores fail-closed as NONE, exactly as in recoverability_experiment.score(). Usage: rescore_recov_local.py <dump.json>"""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import recoverability_experiment as R
def parse2(t):
    m = re.search(r'\{.*\}', t or "", re.S)
    if not m: return None
    try: o = json.loads(m.group(0))
    except Exception: return None
    def pick(v):
        if isinstance(v, str):
            u = v.upper().strip(); return u if u in R.PRED_CLASSES else None
        if isinstance(v, dict):
            for key in ("support", "classification", "label", "supported_by", "answer"):
                if isinstance(v.get(key), str):
                    u = v[key].upper().strip()
                    if u in R.PRED_CLASSES: return u
            for vv in v.values():
                u = pick(vv)
                if u: return u
        return None
    out = {}
    sources = [o.get(k) for k in ("classifications", "classification", "support", "supports", "labels")] + [o]
    for src in sources:
        if isinstance(src, dict):
            for k in R.FACTS:
                if k in src and k not in out:
                    u = pick(src[k])
                    if u: out[k] = u
    return out or None
if __name__ == "__main__":
    path = Path(sys.argv[1]); d = json.load(open(path))
    R._parse = parse2
    rep = R.score(d); rep["meta"] = dict(d.get("meta", {})); rep["meta"]["parser"] = "rescore_recov_local.parse2"
    rep["meta"]["unparsed_cells"] = sum(1 for t in d["texts"] if parse2(t) is None)
    out = path.with_name(path.name.replace("_judge_dump.json", "_report_rescored.json"))
    out.write_text(json.dumps(rep, indent=2))
    for cond, v in rep["rates"].items():
        print(cond, "exact", v["exact_recovery"], "| leak", v["leak_joint_to_positive"]["k"], "/", v["leak_joint_to_positive"]["n"], "| ALT over-red", v["alt_overredaction"]["k"], "/", v["alt_overredaction"]["n"], "| cross", v["cross_class_contam"]["k"], "/", v["cross_class_contam"]["n"])
    for cond in rep["confusion"]: print(" ", cond, json.dumps(rep["confusion"][cond]))
    print("unparsed cells:", rep["meta"]["unparsed_cells"], "of", len(d["texts"]), "| wrote", out.name)
