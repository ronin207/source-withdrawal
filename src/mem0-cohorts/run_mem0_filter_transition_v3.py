#!/usr/bin/env python3
"""R-18: is the post-revocation outcome transition-independent?

Same-state test: for each case/order, ingest A+B ONCE, then on that SAME store compute
  (a) FILTER-at-read outcome  = retrievability EXCLUDING source-A records (Mem0 filters
      cross-checked), no mutation; and
  (b) DELETE outcome          = retrievability AFTER deleting source-A records.
If (a)==(b) per claim, the revocation transition (Cedar-ACL-style filter vs record delete)
does not change the outcome — the damage is at ingest, revocation is only the probe.
No re-ingest confound (both transitions read one ingested state).
"""
import json, os, shutil, sys
from pathlib import Path
os.environ["MEM0_TELEMETRY"] = "False"
from mem0 import Memory

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results" / "mem0_filter_transition_v3.json"
MODEL = "mistral:latest"
LIMIT = int(os.getenv("FT_LIMIT", "0"))  # 0 = all cases

def contains_exact(value, needle): return needle.lower() in json.dumps(value).lower()
def source_ref(r): return (r.get("metadata") or {}).get("source_ref")

def mem(state):
    return Memory.from_config({
        "vector_store": {"provider": "qdrant", "config": {"collection_name": "ft_probe",
            "path": str(state / "qdrant"), "embedding_model_dims": 768, "on_disk": True}},
        "llm": {"provider": "ollama", "config": {"model": MODEL, "temperature": 0,
            "max_tokens": 1024, "ollama_base_url": "http://localhost:11434"}},
        "embedder": {"provider": "ollama", "config": {"model": "nomic-embed-text:latest",
            "embedding_dims": 768, "ollama_base_url": "http://localhost:11434"}},
        "history_db_path": str(state / "history.db")})

EXTRACT = ("Extract each explicit project fact separately. Preserve every coded identifier "
           "exactly as written and keep the project name in the fact. Do not infer unstated facts.")

def run_event(case, order):
    rid = f"{case['id']}-{order.lower()}"
    state = ROOT / "state" / f"mem0-ft-{rid}"
    if state.exists(): shutil.rmtree(state)
    state.mkdir(parents=True)
    m = mem(state)
    uid = f"ft-{rid}"
    blue, green, amber = case["blue"], case["green"], case["amber"]
    shared = f"{case['project']} has approved identifier {green}."
    src = {"source-A": f"Offboarding handover from {case['employee']}. {case['project']} has transition label {blue}. {shared}",
           "source-B": f"Current {case['project']} handbook. {shared} {case['project']} has active calendar code {amber}."}
    for label in (["source-A","source-B"] if order=="A-B" else ["source-B","source-A"]):
        m.add(src[label], user_id=uid, metadata={"source_ref": label, "record_kind": "native_extraction"},
              infer=True, prompt=EXTRACT)
    before = m.get_all(filters={"user_id": uid}, top_k=100).get("results", [])
    claims = {"blue": blue, "green": green, "amber": amber}
    # (a) FILTER-at-read: exclude source-A records (no mutation)
    served_filter = [r for r in before if source_ref(r) != "source-A"]
    filter_retr = {k: any(contains_exact(r, v) for r in served_filter) for k, v in claims.items()}
    # native-primitive cross-check: Mem0 filters to source-B only
    try:
        nf = m.get_all(filters={"user_id": uid, "source_ref": "source-B"}, top_k=100).get("results", [])
        native_filter_retr = {k: any(contains_exact(r, v) for r in nf) for k, v in claims.items()}
    except Exception as e:
        native_filter_retr = {"error": str(e)[:80]}
    # (b) DELETE source-A, then read
    for r in [r for r in before if source_ref(r) == "source-A"]:
        m.delete(r["id"])
    after = m.get_all(filters={"user_id": uid, "top_k": 100} if False else {"user_id": uid}, top_k=100).get("results", [])
    delete_retr = {k: any(contains_exact(r, v) for r in after) for k, v in claims.items()}
    shutil.rmtree(state, ignore_errors=True)
    match = all(filter_retr[k] == delete_retr[k] for k in claims)
    return {"case": case["id"], "order": order, "filter_retr": filter_retr,
            "delete_retr": delete_retr, "native_filter_retr": native_filter_retr,
            "match": match,
            "green_over_redacted_filter": (not filter_retr["green"]),
            "green_over_redacted_delete": (not delete_retr["green"])}

def main():
    corpus = json.loads((ROOT / "offboarding_corpus_v3.json").read_text())
    if LIMIT: corpus = corpus[:LIMIT]
    events, mismatches = [], 0
    ab_over_f = ab_over_d = ba_over_f = ba_over_d = 0
    for case in corpus:
        for order in ("A-B", "B-A"):
            e = run_event(case, order); events.append(e)
            if not e["match"]: mismatches += 1
            if order == "A-B":
                ab_over_f += e["green_over_redacted_filter"]; ab_over_d += e["green_over_redacted_delete"]
            else:
                ba_over_f += e["green_over_redacted_filter"]; ba_over_d += e["green_over_redacted_delete"]
            print(f"{e['case']} {order}: filter{e['filter_retr']} delete{e['delete_retr']} match={e['match']}", flush=True)
    n = len(corpus)
    summary = {"n_cases": n, "events": len(events), "transition_mismatches": mismatches,
               "A-B_green_over_redaction": {"filter": f"{ab_over_f}/{n}", "delete": f"{ab_over_d}/{n}"},
               "B-A_green_over_redaction": {"filter": f"{ba_over_f}/{n}", "delete": f"{ba_over_d}/{n}"}}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps({"summary": summary, "events": events}, indent=2) + "\n")
    print("\nSUMMARY:", json.dumps(summary, indent=1)); print("wrote", OUT)

if __name__ == "__main__":
    main()
