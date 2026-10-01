#!/usr/bin/env python3
"""Approach (ii) Cognee rerun with a FRESH STORE PER EVENT (one subprocess per event).

Why: in run_cognee_approachii.py every event of a case shares one Cognee store. Cognee
keys data rows and graph documents by content hash, and with backend access control off
search does not isolate datasets. The second event of a case (revoke_B) therefore adds a B
row that gets no graph document of its own; delete_data on it reports success while the
first event's B chunk keeps answering the query. Reproduced 2026-09-10 (ir01: single fresh
dataset -> amber absent after delete B; harness sequence -> amber present).

Fix: each event runs in its own subprocess against its own state directory
(state/cognee-approachii-fresh-<tag>/<case>-<revocation>-<order>/). In-process
prune_system between events is NOT used: it corrupts the LanceDB worker's table handles
(attempt 1, 2026-09-10, kept as *.ATTEMPT1-inprocess-prune.json).

Reuses run_event/summarize from the original runner verbatim. Separate result file; never
touches the saved A3 result. Runs all revoke_B events first, then revoke_A. Resumable.
Usage: driver = `python run_cognee_approachii_fresh.py`; worker = `... --worker CASE REV ORDER`.
"""
from __future__ import annotations
import asyncio, json, os, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL = os.getenv("COGNEE_LLM_MODEL", "llama3.1:8b")
_TAG = MODEL.replace(":", "").replace(".", "").replace("/", "")
STATE = HERE / "state" / f"cognee-approachii-fresh-{_TAG}"
RESULT = HERE / "results" / f"cognee_approachii_fresh_result-{_TAG}.json"
REVS = ("revoke_B", "revoke_A")


def worker(case_id: str, revocation: str, order: str) -> None:
    import run_cognee_approachii as h
    import cognee
    st = STATE / f"{case_id}-{revocation}-{order}"
    st.mkdir(parents=True, exist_ok=True)
    cognee.config.set_graph_database_provider("kuzu"); cognee.config.set_vector_db_provider("lancedb")
    cognee.config.data_root_directory(str(st / "data")); cognee.config.system_root_directory(str(st / "system"))
    corpus = json.loads(h.CORPUS.read_text())
    case = next(c for c in corpus if c["id"] == case_id)
    row = asyncio.run(h.run_event(case, revocation, order))
    row["fresh_store_per_event"] = True
    print("@@ROW@@" + json.dumps(row), flush=True)


def driver() -> None:
    import run_cognee_approachii as h
    corpus = json.loads(h.CORPUS.read_text())
    if h.CASE_LIMIT:
        corpus = corpus[:h.CASE_LIMIT]
    orders = h.ORDERS[:h.ORDER_LIMIT] if h.ORDER_LIMIT else h.ORDERS
    rows = json.loads(RESULT.read_text()).get("events", []) if RESULT.exists() else []
    done = {(r["case"], r["revocation"], r["order"]) for r in rows if "verdict" in r or r.get("ingest_ok") is False}
    STATE.mkdir(parents=True, exist_ok=True); RESULT.parent.mkdir(parents=True, exist_ok=True)
    for revocation in REVS:
        for case in corpus:
            for order in orders:
                key = (case["id"], revocation, order)
                if key in done:
                    continue
                p = subprocess.run([sys.executable, __file__, "--worker", *key], capture_output=True, text=True,
                                   cwd=str(HERE), timeout=1800)
                line = next((ln for ln in p.stdout.splitlines() if ln.startswith("@@ROW@@")), None)
                if line:
                    row = json.loads(line[len("@@ROW@@"):])
                else:
                    tail = (p.stderr or p.stdout).strip().splitlines()[-3:]
                    row = {"case": case["id"], "revocation": revocation, "order": order, "ingest_ok": False,
                           "execution_error": {"type": "WorkerFailure", "rc": p.returncode, "message": " | ".join(tail)[:300]}}
                rows.append(row); done.add(key)
                summ = h.summarize(rows, len(corpus)); summ["probe"] += " — FRESH STORE PER EVENT (subprocess per event)"
                RESULT.write_text(json.dumps({"summary": summ, "events": rows}, indent=2) + "\n")
                v = row.get("verdict", {})
                print(f"[{case['id']}/{revocation}/{order}] joint={v.get('joint')} green={v.get('green')} "
                      f"blue={v.get('blue')} amber={v.get('amber')} ok={row.get('ingest_ok')}", flush=True)
    print("\n=== SUMMARY ==="); print(json.dumps(h.summarize(rows, len(corpus)), indent=2)); print("wrote", RESULT.relative_to(HERE))


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "--worker":
        worker(sys.argv[2], sys.argv[3], sys.argv[4])
    else:
        driver()
