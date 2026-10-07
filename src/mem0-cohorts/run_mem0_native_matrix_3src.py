#!/usr/bin/env python3
"""Three-source robustness run: 20 cases x 6 ingestion orders, withdraw A. Summarises by the position of A."""
from __future__ import annotations
import itertools, json, os, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
TEAL2 = os.getenv("MEM0_3SRC_TEAL2", "0") == "1"  # TEAL stated by B and C (two-of-three support)
PROBE = ROOT / ("mem0_native_probe_3src_t2.py" if TEAL2 else "mem0_native_probe_3src.py")
CORPUS = ROOT / "offboarding_corpus_v3.json"
RESULT_DIR = ROOT / "results"
N_CASES = int(os.getenv("MEM0_3SRC_CASES", "20"))
WITHDRAW = os.getenv("MEM0_3SRC_WITHDRAW", "A")
OTHERS = [x for x in "ABC" if x != WITHDRAW]
OWN = {"A": "blue", "B": "amber", "C": "teal"}  # code stated only/first by that source; teal is stated by B and C
SUMMARY = RESULT_DIR / (("t2_" if TEAL2 else "") + (f"mem0_native_matrix_3src_w{WITHDRAW.lower()}.json" if WITHDRAW != "A" else "mem0_native_matrix_3src.json"))
ORDERS = ["-".join(p) for p in itertools.permutations("ABC")]

def contains_exact(value, needle): return needle.lower() in json.dumps(value).lower()

def run_event(case, order):
    run_id = f"{case['id']}-{order.lower()}" if WITHDRAW == "A" else f"{case['id']}-{order.lower()}-w{WITHDRAW.lower()}"
    path = RESULT_DIR / (f"mem0_native3t2_{run_id}.json" if TEAL2 else f"mem0_native3_{run_id}.json")
    if not path.exists():
        env = os.environ.copy(); env.update({"MEM0_NATIVE_CASE": case["id"], "MEM0_NATIVE_ORDER": order, "MEM0_NATIVE_RUN_ID": run_id, "MEM0_NATIVE_WITHDRAW": WITHDRAW})
        subprocess.run([sys.executable, str(PROBE)], cwd=ROOT.parent.parent, env=env, check=True, capture_output=True, text=True)
    pl = json.loads(path.read_text())
    f = pl["facts"]; pre, post, reb = pl["pre_retrievable"], pl["post_retrievable"], pl["rebuild_retrievable"]
    green_recs = [r for r in pl["before"].get("results", []) if contains_exact(r, f["green"])]
    refs = sorted({(r.get("metadata") or {}).get("source_ref", "missing") for r in green_recs})
    valid = pre[f["blue"]] and pre[f["green"]] and pre[f["amber"]] and pre[f["teal"]]
    teal_recs = [r for r in pl["before"].get("results", []) if contains_exact(r, f["teal"])]
    teal_refs = sorted({(r.get("metadata") or {}).get("source_ref", "missing") for r in teal_recs})
    own = OWN[WITHDRAW]
    seq = order.split("-")
    row = {"case": case["id"], "order": order, "withdrawn": WITHDRAW, "position_of_A": seq.index(WITHDRAW) + 1,
           "valid": valid, "green_source_refs_before": refs, "green_record_count_before": len(green_recs),
           "teal_source_refs_before": teal_refs,
           "blue_residual": post[f[own]] if own != "teal" else None,
           "green_lost": pre[f["green"]] and not post[f["green"]],
           "teal_lost": pre[f["teal"]] and not post[f["teal"]],
           "teal_kept": post[f["teal"]],
           "amber_kept": post[f["amber"]],
           "blue_kept": post[f["blue"]],
           "rebuild_green": reb[f["green"]], "rebuild_teal": reb[f["teal"]], "rebuild_blue_residual": reb[f[own]] if own != "teal" else None}
    if WITHDRAW in "BC":
        row["withdrawn_before_other_teal_source"] = seq.index(WITHDRAW) < seq.index("C" if WITHDRAW == "B" else "B")
    return row

def summarise(rows, n_cases):
    v = [r for r in rows if r["valid"]]
    by_pos = {}
    for pos in (1, 2, 3):
        vp = [r for r in v if r["position_of_A"] == pos]
        by_pos[f"withdrawn_position_{pos}"] = {"n": len(vp), "green_lost": sum(r["green_lost"] for r in vp), "teal_lost": sum(r.get("teal_lost", False) for r in vp),
                                       "own_code_residual": sum(bool(r["blue_residual"]) for r in vp),
                                       "amber_kept": sum(r["amber_kept"] for r in vp), "teal_kept": sum(r["teal_kept"] for r in vp), "rebuild_green": sum(r["rebuild_green"] for r in vp)}
    teal_by_precedence = None
    if WITHDRAW in "BC":
        first = [r for r in v if r.get("withdrawn_before_other_teal_source")]
        later = [r for r in v if not r.get("withdrawn_before_other_teal_source")]
        teal_by_precedence = {"withdrawn_precedes_other_teal_source": {"n": len(first), "teal_lost": sum(r["teal_lost"] for r in first)},
                              "withdrawn_follows_other_teal_source": {"n": len(later), "teal_lost": sum(r["teal_lost"] for r in later)}}
    by_order = {o: {"n": sum(1 for r in v if r["order"] == o), "green_lost": sum(r["green_lost"] for r in v if r["order"] == o)} for o in ORDERS}
    sole_A = sum(1 for r in v if r["green_lost"] and r["green_source_refs_before"] == [f"source-{WITHDRAW}"])
    return {"probe": f"mem0 native, three sources (A,B,C all state green; {'B,C state teal' if TEAL2 else 'C alone states teal'}), withdraw {WITHDRAW}, six orders", "model": "mistral:latest",
            "withdrawn": WITHDRAW, "cases": n_cases, "orders": ORDERS, "events": len(rows), "valid_events": len(v), "by_position_of_withdrawn": by_pos, "by_order": by_order,
            "teal_by_precedence": teal_by_precedence, "teal_lost_total": sum(r.get("teal_lost", False) for r in v),
            "green_lost_with_sole_withdrawn_tag": sole_A, "green_lost_total": sum(r["green_lost"] for r in v)}

def main():
    corpus = json.loads(CORPUS.read_text())[:N_CASES]
    rows = json.loads(SUMMARY.read_text())["event_records"] if SUMMARY.exists() else []
    done = {(r["case"], r["order"]) for r in rows}
    for case in corpus:
        for order in ORDERS:
            if (case["id"], order) in done: continue
            try: row = run_event(case, order)
            except Exception as exc: row = {"case": case["id"], "order": order, "withdrawn": WITHDRAW, "position_of_A": order.split("-").index(WITHDRAW) + 1, "valid": False, "error": str(exc)[:300]}
            rows.append(row); done.add((case["id"], order))
            s = summarise(rows, len(corpus)); s["event_records"] = rows
            SUMMARY.write_text(json.dumps(s, indent=2) + "\n")
            print(f"[{case['id']}/{order}/w{WITHDRAW}{'/t2' if TEAL2 else ''}] valid={row.get('valid')} green_lost={row.get('green_lost')} teal_lost={row.get('teal_lost')} refs={row.get('green_source_refs_before')}", flush=True)
    print("=== SUMMARY ==="); s = summarise(rows, len(corpus)); print(json.dumps({k: v for k, v in s.items() if k != 'event_records'}, indent=2))

if __name__ == "__main__":
    main()
