#!/usr/bin/env python3
"""Paraphrase arm: 40 cases x {A-B, B-A}, withdraw A, sources in different genres with the shared claim worded differently.
Records, per event, Mem0's add events for the green fact so each loss or survival can be attributed to a path."""
from __future__ import annotations
import json, os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
PROBE = ROOT / "mem0_native_probe_para.py"
CORPUS = ROOT / "offboarding_corpus_v3.json"
RESULT_DIR = ROOT / "results"
SUMMARY = RESULT_DIR / "mem0_native_matrix_para.json"
ORDERS = ["A-B", "B-A"]

def contains_exact(value, needle): return needle.lower() in json.dumps(value).lower()

def run_event(case, order):
    run_id = f"{case['id']}-{order.lower()}-para"
    path = RESULT_DIR / f"mem0_native_para_{run_id}.json"
    if not path.exists():
        env = os.environ.copy(); env.update({"MEM0_NATIVE_CASE": case["id"], "MEM0_NATIVE_ORDER": order, "MEM0_NATIVE_RUN_ID": run_id})
        subprocess.run([sys.executable, str(PROBE)], cwd=ROOT.parent.parent, env=env, check=True, capture_output=True, text=True)
    pl = json.loads(path.read_text()); f = pl["facts"]; pre, post, reb = pl["pre_retrievable"], pl["post_retrievable"], pl["rebuild_retrievable"]
    green_recs = [r for r in pl["before"].get("results", []) if contains_exact(r, f["green"])]
    refs = sorted({(r.get("metadata") or {}).get("source_ref", "missing") for r in green_recs})
    second = "add_b" if order == "A-B" else "add_a"
    second_events = [(x.get("event"), x.get("memory", "")[:120]) for x in pl[second].get("results", []) if contains_exact(x, f["green"])]
    return {"case": case["id"], "order": order, "valid": bool(pre[f["blue"]] and pre[f["green"]] and pre[f["amber"]]),
            "green_source_refs_before": refs, "green_record_count_before": len(green_recs),
            "green_texts_before": [r["memory"][:120] for r in green_recs],
            "second_writer_green_events": second_events,
            "blue_residual": post[f["blue"]], "green_lost": pre[f["green"]] and not post[f["green"]], "amber_kept": post[f["amber"]],
            "rebuild_green": reb[f["green"]], "source_a": pl["source_a"], "source_b": pl["source_b"]}

def summarise(rows):
    v = [r for r in rows if r["valid"]]
    out = {"probe": "mem0 native, paraphrased two-genre sources, withdraw A", "model": "mistral:latest", "events": len(rows), "valid_events": len(v)}
    for o in ORDERS:
        vo = [r for r in v if r["order"] == o]
        out[o] = {"n": len(vo), "green_lost": sum(r["green_lost"] for r in vo), "blue_residual": sum(r["blue_residual"] for r in vo),
                  "amber_kept": sum(r["amber_kept"] for r in vo), "rebuild_green": sum(r["rebuild_green"] for r in vo),
                  "green_single_record_before": sum(1 for r in vo if r["green_record_count_before"] == 1),
                  "green_two_or_more_records_before": sum(1 for r in vo if r["green_record_count_before"] >= 2),
                  "second_writer_green_event_counts": {}}
        from collections import Counter
        c = Counter()
        for r in vo:
            evs = [e for e, _ in r["second_writer_green_events"]]
            c[",".join(evs) if evs else "no green event (silent skip)"] += 1
        out[o]["second_writer_green_event_counts"] = dict(c)
    return out

def main():
    corpus = json.loads(CORPUS.read_text())
    rows = json.loads(SUMMARY.read_text())["event_records"] if SUMMARY.exists() else []
    done = {(r["case"], r["order"]) for r in rows}
    for case in corpus:
        for order in ORDERS:
            if (case["id"], order) in done: continue
            try: row = run_event(case, order)
            except Exception as exc: row = {"case": case["id"], "order": order, "valid": False, "error": str(exc)[:300]}
            rows.append(row); done.add((case["id"], order))
            s = summarise(rows); s["event_records"] = rows; SUMMARY.write_text(json.dumps(s, indent=2) + "\n")
            print(f"[{case['id']}/{order}/para] valid={row.get('valid')} green_lost={row.get('green_lost')} refs={row.get('green_source_refs_before')} events={row.get('second_writer_green_events')}", flush=True)
    print("=== SUMMARY ==="); s = summarise(rows); print(json.dumps(s, indent=2))

if __name__ == "__main__":
    main()
