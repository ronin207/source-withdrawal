#!/usr/bin/env python3
"""Approach (ii) — Mem0 real source-revocation on the corpus's ORIGINAL texts.

Twin of run_zep_approachii.py. Ingests corpus-v4 source_a/source_b verbatim (joint code in
A only, inside the conditional rule; green in both; blue in A; amber in B). Source = caller
metadata (source_ref). Tests BOTH revocations against corpus oracle[revocation]:
  revoke_A = delete records tagged source-A ; revoke_B = delete records tagged source-B.
Non-circular joint signal is joint leak under revoke_B (joint text tied to A survives B's
revocation, though a joint fact must drop when either contributor is revoked).

F4.1 triple recorded per code: before_present (i), provenance_before = source_refs whose
records carry the code (ii), after residue (iii).

Env: work/empirical-validation/envs/mem0/bin/python . Ollama local, sequential.
MEM0_MODEL selects extractor. CASE_LIMIT / ORDER_LIMIT for smoke.
"""
from __future__ import annotations
import json, os, shutil
from pathlib import Path
from uuid import uuid4
from mem0 import Memory

HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus-v4-matched.json"
MODEL = os.getenv("MEM0_MODEL", "llama3.1:8b")
_TAG = MODEL.replace(":", "").replace(".", "").replace("/", "")
STATE = HERE / "state" / f"mem0-approachii-{_TAG}"
RESULT = HERE / "results" / f"mem0_approachii_result-{_TAG}.json"
ORDERS = ("A_first", "B_first")
REVOCATIONS = ("revoke_A", "revoke_B")
CASE_LIMIT = int(os.getenv("CASE_LIMIT", "0")) or None
ORDER_LIMIT = int(os.getenv("ORDER_LIMIT", "0")) or None
RESUME = os.getenv("LIVE_RESUME") == "1"


def make_memory(run_id):
    return Memory.from_config({
        "vector_store": {"provider": "qdrant", "config": {"collection_name": f"m_{run_id}",
                          "path": str(STATE / f"qdrant-{run_id}"), "embedding_model_dims": 768}},
        "llm": {"provider": "ollama", "config": {"model": MODEL, "temperature": 0, "ollama_base_url": "http://localhost:11434"}},
        "embedder": {"provider": "ollama", "config": {"model": "nomic-embed-text:latest", "ollama_base_url": "http://localhost:11434"}},
    })


def code_state(mem, user_id, code):
    allrec = mem.get_all(filters={"user_id": user_id}, top_k=100).get("results", [])
    hits = [r for r in allrec if code.lower() in json.dumps(r).lower()]
    prov = sorted({(r.get("metadata") or {}).get("source_ref") for r in hits if (r.get("metadata") or {}).get("source_ref")})
    return {"records": len(hits), "retrievable": bool(hits), "provenance": prov,
            "evidence": [(r.get("memory") or "")[:140] for r in hits][:4]}


def run_event(case, revocation, order):
    run_id = f"{case['id']}-{revocation}-{order}-{uuid4().hex[:8]}"
    user_id = f"m2-{run_id}"
    mem = make_memory(run_id)
    specs = [("source-A", case["source_a"]), ("source-B", case["source_b"])]
    if order == "B_first":
        specs = list(reversed(specs))
    for label, text in specs:
        mem.add(text, user_id=user_id, metadata={"source_ref": label})

    codes = {k: case["claims"][k]["code"] for k in ("blue", "amber", "green", "joint")}
    before = {k: code_state(mem, user_id, v) for k, v in codes.items()}

    revoked = "source-A" if revocation == "revoke_A" else "source-B"
    allrec = mem.get_all(filters={"user_id": user_id}, top_k=100).get("results", [])
    for rid in [r["id"] for r in allrec if (r.get("metadata") or {}).get("source_ref") == revoked]:
        mem.delete(rid)

    after = {k: code_state(mem, user_id, v) for k, v in codes.items()}
    oracle = case["oracle"][revocation]
    verdict = {}
    for k in codes:
        want = oracle[k]; ret = after[k]["retrievable"]
        verdict[k] = ("leak" if ret else "correct_drop") if want == "drop" else ("correct_keep" if ret else "over_redaction")
    return {"case": case["id"], "system": case["system"], "revocation": revocation, "order": order,
            "codes": codes, "oracle": oracle,
            "before": before,
            "before_present": {k: before[k]["retrievable"] for k in codes},
            "provenance_before": {k: before[k]["provenance"] for k in codes},
            "after": after, "verdict": verdict,
            # gate on the three TEST codes only; joint absence is faithful behaviour (F4.1 trap #2).
            "ingest_ok": all(before[k]["retrievable"] for k in ("blue", "amber", "green"))}


def summarize(rows, n_cases):
    valid = [r for r in rows if r.get("ingest_ok") and "verdict" in r]
    per = {}
    for rev in REVOCATIONS:
        vr = [r for r in valid if r["revocation"] == rev]
        per[rev] = {k: {"n": sum(1 for r in vr),
                        "leak": sum(r["verdict"][k] == "leak" for r in vr),
                        "correct_drop": sum(r["verdict"][k] == "correct_drop" for r in vr),
                        "correct_keep": sum(r["verdict"][k] == "correct_keep" for r in vr),
                        "over_redaction": sum(r["verdict"][k] == "over_redaction" for r in vr)}
                    for k in ("blue", "amber", "green", "joint")}
    jb = per.get("revoke_B", {}).get("joint", {}); gb = per.get("revoke_B", {}).get("green", {})
    return {"probe": "approach(ii) mem0, ORIGINAL corpus texts, both revocations", "model": MODEL,
            "n_cases_target": n_cases, "n_events_valid": len(valid), "per_revocation": per,
            "headline": (f"joint leak under revoke_B {jb.get('leak',0)}/{jb.get('n',0)}; "
                         f"green correct_keep under revoke_B {gb.get('correct_keep',0)}/{gb.get('n',0)}")}


def main():
    corpus = json.loads(CORPUS.read_text())
    if CASE_LIMIT:
        corpus = corpus[:CASE_LIMIT]
    orders = ORDERS[:ORDER_LIMIT] if ORDER_LIMIT else ORDERS
    prior = json.loads(RESULT.read_text()).get("events", []) if (RESUME and RESULT.exists()) else []
    if not RESUME and STATE.exists():
        shutil.rmtree(STATE)
    STATE.mkdir(parents=True, exist_ok=True); RESULT.parent.mkdir(parents=True, exist_ok=True)
    rows = list(prior)
    done = {(r["case"], r["revocation"], r["order"]) for r in rows if "verdict" in r or r.get("ingest_ok") is False}
    for case in corpus:
        for revocation in REVOCATIONS:
            for order in orders:
                if (case["id"], revocation, order) in done:
                    continue
                try:
                    row = run_event(case, revocation, order)
                except Exception as exc:
                    row = {"case": case["id"], "revocation": revocation, "order": order, "ingest_ok": False,
                           "execution_error": {"type": type(exc).__name__, "message": str(exc)[:300]}}
                rows.append(row); done.add((case["id"], revocation, order))
                RESULT.write_text(json.dumps({"summary": summarize(rows, len(corpus)), "events": rows}, indent=2) + "\n")
                v = row.get("verdict", {})
                print(f"[{case['id']}/{revocation}/{order}] joint={v.get('joint')} green={v.get('green')} "
                      f"blue={v.get('blue')} amber={v.get('amber')} ok={row.get('ingest_ok')}", flush=True)
    print("\n=== SUMMARY ==="); print(json.dumps(summarize(rows, len(corpus)), indent=2)); print("wrote", RESULT.relative_to(HERE))


if __name__ == "__main__":
    main()
