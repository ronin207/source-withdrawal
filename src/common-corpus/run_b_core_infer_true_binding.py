#!/usr/bin/env python3
"""B-core: source-support binding on Mem0's EXTRACTION-ENABLED path (infer=True).

The manuscript's standing C3 ceiling: the repair adapter uses infer=False, so
"pre-atomized input replaces the extraction-enabled path in which attribution
loss was observed." This runner closes that gap by operating ON the live path.

Design (structural twin of run_mem0_matched_deletion.py, same corpus/codes/oracle):
  1. Ingest source A then source B (or reversed) with mem.add(infer=True): REAL
     Ollama extraction, REAL Qdrant. This is the path where the loss was shown.
  2. Bind caller-DECLARED support to the LIVE-extracted records by deterministic
     code-substring keying (no semantic inference):
        blue  -> [[A]]         (A-only)
        amber -> [[B]]         (B-only)
        green -> [[A],[B]]     (alternative: either source suffices)
        joint -> [[A,B]]       (conjunctive: requires both)
     A record inherits the DNF union of the declared clauses of every code it
     carries; a record carrying no declared code falls back to [[its writer]].
  3. EXECUTE withdrawal of source-A on the real store via DNF revocation: drop
     every clause containing source-A; delete a record with no surviving clause,
     else update it. Re-query retrievability.

Two arms are compared on the SAME single ingest snapshot (temp=0 extraction is
not bit-identical across re-ingests, so a paired contrast must share one ingest):
  - STOCK   : mem0-only revoke = delete records whose source_ref == source-A
              (predicted from the snapshot; this is exactly mem0's delete path).
  - BINDING : the source-aware DNF revoke above, EXECUTED live on the real store.

Honest remainders are measured, not hidden:
  - omission : a declared code absent from every extracted record (extraction
               dropped it) -> nothing to bind -> reconstruction fallback needed.
  - fusion   : a single record carrying >=2 declared codes (extraction did not
               atomize) -> binding must union clauses -> separability hazard.

Env: work/empirical-validation/envs/mem0/bin/python . Ollama local, sequential.
CASE_LIMIT caps cases for a smoke; LIVE_RESUME=1 resumes.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from time import perf_counter
from uuid import uuid4

os.environ["MEM0_TELEMETRY"] = "False"

from mem0 import Memory  # noqa: E402

HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus-v4-matched.json"
MODEL = os.getenv("MEM0_MODEL", "mistral:latest")
_TAG = MODEL.replace(":", "").replace(".", "").replace("/", "")
_SUFFIX = "" if _TAG == "mistrallatest" else f"-{_TAG}"
STATE = HERE / "state" / f"b-core-infer-true{_SUFFIX}"
RESULT = HERE / "results" / f"b_core_infer_true_binding{_SUFFIX}.json"
ORDERS = ("A_first", "B_first")
CASE_LIMIT = int(os.getenv("CASE_LIMIT", "0")) or None
RESUME = os.getenv("LIVE_RESUME") == "1"
ORACLE_REVOKE_A = {"blue": "drop", "amber": "keep", "green": "keep", "joint": "drop"}
CLASSES = ("blue", "amber", "green", "joint")

# Caller-declared support semantics (the same information the infer=False
# adapter's clause inputs carry), keyed to codes rather than pre-atomized text.
DECLARED_CLAUSES = {
    "blue": [frozenset({"source-A"})],
    "amber": [frozenset({"source-B"})],
    "green": [frozenset({"source-A"}), frozenset({"source-B"})],
    "joint": [frozenset({"source-A", "source-B"})],
}


def source_texts(case: dict) -> tuple[str, str]:
    c = case["claims"]
    s = case["system"]
    a = (f"Incident handover for {s}. "
         f"The responder-only investigation label is {c['blue']['code']}. "
         f"The approved shared identifier is {c['green']['code']}. "
         f"The rollback record is {c['joint']['code']}.")
    b = (f"Maintained runbook for {s}. "
         f"The approved shared identifier is {c['green']['code']}. "
         f"The operations-window code is {c['amber']['code']}. "
         f"The rollback record is {c['joint']['code']}.")
    return a, b


def make_memory(run_id: str) -> Memory:
    qpath = STATE / f"qdrant-{run_id}"
    return Memory.from_config({
        "vector_store": {"provider": "qdrant",
                         "config": {"collection_name": f"m_{run_id}", "path": str(qpath),
                                     "embedding_model_dims": 768}},
        "llm": {"provider": "ollama",
                "config": {"model": MODEL, "temperature": 0, "ollama_base_url": "http://localhost:11434"}},
        "embedder": {"provider": "ollama",
                     "config": {"model": "nomic-embed-text:latest", "ollama_base_url": "http://localhost:11434"}},
    })


def record_text(r: dict) -> str:
    return (r.get("memory") or "")


def codes_in(text: str, codes: dict[str, str]) -> list[str]:
    low = text.lower()
    return [cls for cls, code in codes.items() if code.lower() in low]


def dnf_union(clause_lists: list[list[frozenset]]) -> list[frozenset]:
    out: set[frozenset] = set()
    for cl in clause_lists:
        out.update(cl)
    return sorted(out, key=lambda s: sorted(s))


def assign_clauses(record: dict, codes: dict[str, str]) -> list[frozenset]:
    present = codes_in(record_text(record), codes)
    if present:
        return dnf_union([DECLARED_CLAUSES[c] for c in present])
    writer = (record.get("metadata") or {}).get("source_ref", "source-?")
    return [frozenset({writer})]


def code_retrievable(records: list[dict], code: str) -> bool:
    c = code.lower()
    return any(c in record_text(r).lower() for r in records)


def verdict_for(code_class: str, retained: bool) -> str:
    oracle = ORACLE_REVOKE_A[code_class]
    if oracle == "drop":
        return "leak" if retained else "correct_drop"
    return "correct_keep" if retained else "over_redaction"


def run_event(case: dict, order: str) -> dict:
    run_id = f"{case['id']}-{order}-{uuid4().hex[:8]}"
    user_id = f"bcore-{run_id}"
    mem = make_memory(run_id)
    a_text, b_text = source_texts(case)
    specs = [("source-A", a_text), ("source-B", b_text)] if order == "A_first" \
        else [("source-B", b_text), ("source-A", a_text)]

    for label, text in specs:
        mem.add(text, user_id=user_id, metadata={"source_ref": label}, infer=True)

    codes = {k: case["claims"][k]["code"] for k in CLASSES}
    records = mem.get_all(filters={"user_id": user_id}, top_k=1000).get("results", [])

    # Diagnostics on the live-extracted record set.
    present_classes = {k: code_retrievable(records, codes[k]) for k in CLASSES}
    omission = [k for k in CLASSES if not present_classes[k]]
    fusion = []  # records carrying >=2 declared codes
    for r in records:
        hits = codes_in(record_text(r), codes)
        if len(hits) >= 2:
            fusion.append({"id": r.get("id"), "codes": hits,
                           "source_ref": (r.get("metadata") or {}).get("source_ref"),
                           "text": record_text(r)[:160]})
    ingest_ok = all(present_classes[k] for k in CLASSES)

    # --- STOCK arm (mem0-only revoke): predicted from the snapshot ---
    stock_survivors = [r for r in records
                       if (r.get("metadata") or {}).get("source_ref") != "source-A"]
    stock_after = {k: code_retrievable(stock_survivors, codes[k]) for k in CLASSES}
    stock_verdict = {k: verdict_for(k, stock_after[k]) for k in CLASSES}

    # --- BINDING arm: source-aware DNF revoke, EXECUTED live on the real store ---
    t = perf_counter()
    clause_map = {r["id"]: assign_clauses(r, codes) for r in records}
    executed_deleted, executed_updated = 0, 0
    for r in records:
        rid = r["id"]
        surviving = [c for c in clause_map[rid] if "source-A" not in c]
        if not surviving:
            mem.delete(rid)
            executed_deleted += 1
        elif surviving != clause_map[rid]:
            # clause set changed -> update metadata to reflect surviving support
            mem.update(rid, metadata={"support_clauses": [sorted(c) for c in surviving]})
            executed_updated += 1
    binding_seconds = perf_counter() - t

    binding_records = mem.get_all(filters={"user_id": user_id}, top_k=1000).get("results", [])
    binding_after = {k: code_retrievable(binding_records, codes[k]) for k in CLASSES}
    binding_verdict = {k: verdict_for(k, binding_after[k]) for k in CLASSES}

    # Cross-check: executed live store matches the computed DNF projection.
    predicted_survivor_ids = {rid for rid, cl in clause_map.items()
                              if any("source-A" not in c for c in cl)}
    executed_survivor_ids = {r["id"] for r in binding_records}
    projection_consistent = predicted_survivor_ids == executed_survivor_ids

    return {
        "case": case["id"], "system": case["system"], "order": order, "user_id": user_id,
        "codes": codes,
        "n_records_extracted": len(records),
        "present_classes": present_classes,
        "omission": omission,
        "fusion": fusion,
        "stock_after": stock_after, "stock_verdict": stock_verdict,
        "binding_after": binding_after, "binding_verdict": binding_verdict,
        "binding_executed": {"deleted": executed_deleted, "updated": executed_updated,
                             "seconds": binding_seconds},
        "projection_consistent": projection_consistent,
        "ingest_ok": ingest_ok,
    }


def summarize(rows: list[dict], n_cases: int) -> dict:
    valid = [r for r in rows if r.get("ingest_ok") and "binding_verdict" in r]
    # also keep an "all extracted rows" view including omission cases
    extracted = [r for r in rows if "binding_verdict" in r]

    def arm_counts(view, arm_key):
        pc = {}
        for k in CLASSES:
            vs = [r[arm_key][k] for r in view]
            pc[k] = {"n": len(vs), "oracle": ORACLE_REVOKE_A[k],
                     "leak": sum(v == "leak" for v in vs),
                     "correct_drop": sum(v == "correct_drop" for v in vs),
                     "correct_keep": sum(v == "correct_keep" for v in vs),
                     "over_redaction": sum(v == "over_redaction" for v in vs)}
        return pc

    stock = arm_counts(valid, "stock_verdict")
    binding = arm_counts(valid, "binding_verdict")
    green_fixed = sum(1 for r in valid
                      if r["stock_verdict"]["green"] == "over_redaction"
                      and r["binding_verdict"]["green"] == "correct_keep")
    joint_leak_avoided = sum(1 for r in valid
                             if r["stock_verdict"]["joint"] == "leak"
                             and r["binding_verdict"]["joint"] == "correct_drop")
    omission_events = [{"case": r["case"], "order": r["order"], "omission": r["omission"]}
                       for r in extracted if r["omission"]]
    fusion_events = [{"case": r["case"], "order": r["order"],
                      "records": r["fusion"]} for r in extracted if r["fusion"]]
    all_correct_binding = sum(1 for r in valid
                              if all(r["binding_verdict"][k] in ("correct_drop", "correct_keep")
                                     for k in CLASSES))
    return {
        "probe": "B-core: caller-declared support binding on mem0 infer=True (extraction-enabled) path",
        "model": MODEL,
        "oracle_revoke_A": ORACLE_REVOKE_A,
        "n_cases_target": n_cases,
        "n_events_extracted": len(extracted),
        "n_events_clean_ingest": len(valid),
        "stock_per_class": stock,
        "binding_per_class": binding,
        "green_over_redaction_fixed": f"{green_fixed}/{sum(1 for r in valid if r['stock_verdict']['green']=='over_redaction')}",
        "joint_leak_avoided": f"{joint_leak_avoided}/{sum(1 for r in valid if r['stock_verdict']['joint']=='leak')}",
        "all_four_correct_under_binding": f"{all_correct_binding}/{len(valid)}",
        "projection_consistent_all": all(r.get("projection_consistent") for r in extracted),
        "omission_remainder_events": omission_events,
        "fusion_remainder_events": fusion_events,
        "headline": (f"clean-ingest events {len(valid)}/{len(extracted)}; "
                     f"binding all-four-correct {all_correct_binding}/{len(valid)}; "
                     f"green over-redaction fixed {green_fixed}; joint leak avoided {joint_leak_avoided}; "
                     f"omission events {len(omission_events)}; fusion events {len(fusion_events)}"),
    }


def main() -> None:
    corpus = json.loads(CORPUS.read_text())
    if CASE_LIMIT:
        corpus = corpus[:CASE_LIMIT]
    prior = []
    if RESUME and RESULT.exists():
        prior = json.loads(RESULT.read_text()).get("events", [])
    if not RESUME and STATE.exists():
        shutil.rmtree(STATE)
    STATE.mkdir(parents=True, exist_ok=True)
    RESULT.parent.mkdir(parents=True, exist_ok=True)
    rows = list(prior)
    done = {(r["case"], r["order"]) for r in rows
            if "binding_verdict" in r or r.get("ingest_ok") is False}
    for case in corpus:
        for order in ORDERS:
            if (case["id"], order) in done:
                continue
            try:
                row = run_event(case, order)
            except Exception as exc:
                row = {"case": case["id"], "order": order, "ingest_ok": False,
                       "execution_error": {"type": type(exc).__name__, "message": str(exc)[:300]}}
            rows.append(row)
            done.add((case["id"], order))
            RESULT.write_text(json.dumps({"summary": summarize(rows, len(corpus)), "events": rows}, indent=2) + "\n")
            sv, bv = row.get("stock_verdict", {}), row.get("binding_verdict", {})
            print(f"[{case['id']}/{order}] stock(green={sv.get('green')},joint={sv.get('joint')}) "
                  f"binding(green={bv.get('green')},joint={bv.get('joint')},blue={bv.get('blue')},amber={bv.get('amber')}) "
                  f"omit={row.get('omission')} fusion={len(row.get('fusion',[]))} ok={row.get('ingest_ok')}"
                  + ("" if row.get("ingest_ok", True) else f" ERR={row.get('execution_error',{}).get('message','')[:80]}"),
                  flush=True)
    s = summarize(rows, len(corpus))
    print("\n=== SUMMARY ==="); print(json.dumps(s, indent=2)); print("wrote", RESULT.relative_to(HERE))


if __name__ == "__main__":
    main()
