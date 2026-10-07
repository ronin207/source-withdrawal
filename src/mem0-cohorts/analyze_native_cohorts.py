#!/usr/bin/env python3
"""Sequential analyses over every Mem0 native payload on disk (four cohorts, 640 events).
1. Cross-attribution at ingest: records whose text carries an identifier the tagged source never stated.
2. Path attribution: how each loss and survival of the shared identifier arose (silent skip / ADD / UPDATE / NONE).
4. Cost: seconds for add, delete, rebuild per cohort; intervention timings from the repair summaries."""
from __future__ import annotations
import json, glob, re, statistics
from collections import Counter, defaultdict
from pathlib import Path
R = Path(__file__).resolve().parent / "results"

COHORTS = {
    "two-source, identical wording":  ("mem0_native_[a-z][a-z][0-9][0-9]-*.json", "A"),
    "three-source, withdraw A":       ("mem0_native3_*-w?.json:A", "A"),
    "three-source, withdraw B":       ("mem0_native3_*-wb.json", "B"),
    "three-source, withdraw C":       ("mem0_native3_*-wc.json", "C"),
    "three-source, two-of-three (withdraw B)": ("mem0_native3t2_*-wb.json", "B"),
    "two-source, paraphrased":        ("mem0_native_para_*.json", "A"),
}
def files_for(pattern):
    if pattern.endswith(":A"):  # withdraw-A three-source files have no -w suffix
        pat = pattern[:-2].replace("-w?", "")
        return [f for f in glob.glob(str(R / "mem0_native3_*.json")) if not re.search(r"-w[bc]\.json$", f)]
    return glob.glob(str(R / pattern))

def contains(text, needle): return needle.lower() in text.lower()
def tag(rec): return (rec.get("metadata") or {}).get("source_ref", "missing")

def analyse(cohort, files, withdrawn):
    out = {"cohort": cohort, "withdrawn": withdrawn, "events": 0, "valid": 0,
           "cross_attributed_records": 0, "events_with_cross_attribution": 0, "cross_by_identifier": Counter(), "cross_by_tag": Counter(),
           "cross_events_residual_after_withdrawal": 0,
           "green_paths": Counter(), "green_paths_by_outcome": Counter(),
           "timings": defaultdict(list)}
    for f in sorted(files):
        p = json.load(open(f)); out["events"] += 1
        facts = p["facts"]; pre = p["pre_retrievable"]; post = p["post_retrievable"]
        valid = all(pre.get(v, False) for v in facts.values())
        if not valid: continue
        out["valid"] += 1
        sources = {"source-A": p["source_a"], "source-B": p["source_b"]}
        if "source_c" in p: sources["source-C"] = p["source_c"]
        # 1. cross-attribution at ingest
        cross_here = 0
        for rec in p["before"].get("results", []):
            t = tag(rec); src = sources.get(t, "")
            for name, ident in facts.items():
                if contains(rec.get("memory", ""), ident) and not contains(src, ident):
                    cross_here += 1; out["cross_by_identifier"][name] += 1; out["cross_by_tag"][t] += 1
        if cross_here:
            out["events_with_cross_attribution"] += 1; out["cross_attributed_records"] += cross_here
            own = {"A": "blue", "B": "amber", "C": "teal"}.get(withdrawn)
            if own in facts and post.get(facts[own]): out["cross_events_residual_after_withdrawal"] += 1
        # 2. path attribution for the shared identifier (green)
        green = facts["green"]
        order = p["order"].split("-")
        first = order[0]
        lost = pre[green] and not post[green]
        if first == withdrawn:
            later = [l for l in order if l != withdrawn]
            evs = []
            for l in later:
                add = p.get(f"add_{l.lower()}", {})
                e = [x.get("event") for x in add.get("results", []) if contains(json.dumps(x), green)]
                evs.append("+".join(e) if e else "silent-skip")
            path = " / ".join(evs)
            out["green_paths"][path] += 1
            out["green_paths_by_outcome"][(path, "lost" if lost else "kept")] += 1
        # 4. timings
        for k, v in p.get("timings_seconds", {}).items():
            key = re.sub(r"add_[abc]", "add_per_source", k); key = re.sub(r"rebuild.*", "rebuild", key); key = re.sub(r"delete.*", "delete", key)
            out["timings"][key].append(v)
    out["timings"] = {k: {"n": len(v), "median": round(statistics.median(v), 3), "mean": round(statistics.mean(v), 3)} for k, v in out["timings"].items()}
    out["cross_by_identifier"] = dict(out["cross_by_identifier"]); out["cross_by_tag"] = dict(out["cross_by_tag"])
    out["green_paths"] = dict(out["green_paths"])
    out["green_paths_by_outcome"] = {f"{k[0]} -> {k[1]}": v for k, v in out["green_paths_by_outcome"].items()}
    return out

results = [analyse(c, files_for(pat), w) for c, (pat, w) in COHORTS.items()]
# intervention timings from the repair summaries
extra = {}
for f in ("mem0_support_ledger_repair_v3.json", "source_bound_mem0_scale.json"):
    s = json.load(open(R / f))
    extra[f] = {k: s[k] for k in s if "second" in k or "speedup" in k}
summary = {"cohorts": results, "intervention_timings": extra,
           "totals": {"events": sum(r["events"] for r in results), "valid": sum(r["valid"] for r in results),
                      "cross_attributed_records": sum(r["cross_attributed_records"] for r in results),
                      "events_with_cross_attribution": sum(r["events_with_cross_attribution"] for r in results)}}
(R / "analysis_native_cohorts.json").write_text(json.dumps(summary, indent=2) + "\n")
for r in results:
    print(f"== {r['cohort']} (withdraw {r['withdrawn']}): events {r['events']}, valid {r['valid']}")
    print(f"   cross-attributed records {r['cross_attributed_records']} in {r['events_with_cross_attribution']} events; by identifier {r['cross_by_identifier']}; by tag {r['cross_by_tag']}; residual after withdrawal {r['cross_events_residual_after_withdrawal']}")
    print(f"   green paths (withdrawn source first): {r['green_paths_by_outcome']}")
    print(f"   timings: {r['timings']}")
print("intervention:", json.dumps(extra, indent=1))
print("totals:", summary["totals"])
