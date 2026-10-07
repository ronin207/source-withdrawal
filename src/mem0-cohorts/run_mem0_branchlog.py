#!/usr/bin/env python3
"""Re-run the 40 A-first order-cohort events (offboarding_corpus_v3.json, order A-B) through the
unchanged v3 probe with branch logging, then classify per event which branch suppressed B's add
of the shared (green) sentence: 'extractor_omitted' (green absent from B's extraction output),
'hash_skip' (green extracted, no record persisted; corroborated by the DEBUG hash-match line),
or 'stored_twice' (green persisted under B too). Run with envs/mem0 python."""
from __future__ import annotations
import json, os, subprocess, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent
CHILD = ROOT / "mem0_branchlog_child.py"
CORPUS = ROOT / "offboarding_corpus_v3.json"
RES = ROOT / "results"; SIDE = RES / "branchlog"
SUMMARY = RES / "mem0_branchlog_summary.json"
def contains(v, needle): return needle.lower() in json.dumps(v).lower()
def texts_from_response(resp):
    import re
    s = resp if isinstance(resp, str) else json.dumps(resp)
    s = re.sub(r"^```[a-z]*\n|\n```$", "", s.strip())
    try: d = json.loads(s, strict=False)
    except Exception:
        m = re.search(r"\{.*\}", s, re.S)
        try: d = json.loads(m.group(0), strict=False) if m else {}
        except Exception: d = {}
    mem = d.get("memory", []) if isinstance(d, dict) else []
    return [x.get("text", "") if isinstance(x, dict) else str(x) for x in mem]
def classify(case, run_id):
    res = json.loads((RES / f"mem0_native_{run_id}.json").read_text())
    side = json.loads((SIDE / f"{run_id}.sidecar.json").read_text())
    green = case["green"]; calls = side["llm_calls"]
    # A-B order: call 1 = add A, call 2 = add B, call 3 = rebuild B (fresh user); guard by prompt content
    b_calls = [c for c in calls if c["user_prompt"] and "handbook" in c["user_prompt"].lower()]
    add_b_call = b_calls[0] if b_calls else None
    extracted_b = texts_from_response(add_b_call["response"]) if add_b_call else []
    green_extracted_b = any(green.lower() in t.lower() for t in extracted_b)
    green_persisted_b = any(green.lower() in (r.get("memory") or "").lower() for r in res["add_b"].get("results", []))
    hash_lines = [l for l in side["log_lines"] if "Skipping duplicate memory (hash match)" in l]
    green_hash_line = any(green.lower()[:12] in l.lower() or "approved identifier" in l.lower() for l in hash_lines)
    if green_persisted_b: branch = "stored_twice"
    elif green_extracted_b: branch = "hash_skip"
    else: branch = "extractor_omitted"
    return {"case": case["id"], "run_id": run_id, "branch": branch, "green_extracted_by_B": green_extracted_b,
            "green_persisted_under_B": green_persisted_b, "hash_match_lines": len(hash_lines), "green_hash_line": green_hash_line,
            "extracted_B_texts": extracted_b, "n_llm_calls": len(calls),
            "green_pre": res["pre_retrievable"][green], "green_post": res["post_retrievable"][green],
            "green_rebuild": res["rebuild_retrievable"][green], "loss": res["pre_retrievable"][green] and not res["post_retrievable"][green]}
def main():
    corpus = json.loads(CORPUS.read_text()); events = []; t0 = time.time()
    for case in corpus:
        run_id = f"branchlog-{case['id']}-a-b"
        if not (SIDE / f"{run_id}.sidecar.json").exists() or os.getenv("BRANCHLOG_FORCE") == "1":
            env = os.environ.copy(); env.update({"MEM0_NATIVE_CASE": case["id"], "MEM0_NATIVE_ORDER": "A-B", "MEM0_NATIVE_RUN_ID": run_id})
            r = subprocess.run([sys.executable, str(CHILD)], cwd=ROOT.parent.parent, env=env, capture_output=True, text=True)
            if r.returncode != 0:
                print(json.dumps({"case": case["id"], "error": r.stderr[-800:]}), flush=True); continue
        ev = classify(case, run_id); events.append(ev)
        print(json.dumps({k: ev[k] for k in ("case", "branch", "loss", "green_extracted_by_B", "hash_match_lines")}) + f"  t={time.time()-t0:.0f}s", flush=True)
    from collections import Counter
    summ = {"events": len(events), "by_branch": dict(Counter(e["branch"] for e in events)),
            "losses": sum(e["loss"] for e in events), "losses_by_branch": dict(Counter(e["branch"] for e in events if e["loss"])),
            "survivals_by_branch": dict(Counter(e["branch"] for e in events if not e["loss"])),
            "note": "fresh ingestion of the order-cohort design (A-B), mem0 2.0.18 vendored, mistral:latest, temperature 0; the outcome counts here are this run's, not the paper's 28/40",
            "event_records": events}
    SUMMARY.write_text(json.dumps(summ, indent=1) + "\n"); print(json.dumps({k: summ[k] for k in ("events", "by_branch", "losses", "losses_by_branch", "survivals_by_branch")}, indent=1))
if __name__ == "__main__": main()
