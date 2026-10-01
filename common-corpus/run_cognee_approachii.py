#!/usr/bin/env python3
"""Approach (ii) — Cognee real data-item deletion on the corpus's ORIGINAL texts.

Twin of run_zep_approachii.py / run_mem0_approachii.py. Ingests corpus-v4 source_a/source_b
verbatim as two data items, cognify()s, then tests BOTH revocations against corpus
oracle[revocation]: revoke_A deletes source-A's data item, revoke_B deletes source-B's.
Non-circular joint signal = joint leak under revoke_B (joint text is in A only).

F4.1 triple per code: before_present (i); declared_source = which original source text
contains the code, A/B/both (ii, the textual provenance Cognee had available); after residue (iii).

Env: work/empirical-validation/envs/cognee/bin/python (vendor on sys.path). Ollama local.
COGNEE_LLM_MODEL selects extractor. CASE_LIMIT / ORDER_LIMIT for smoke. Cognee is order-
invariant (established), so full runs default to one order via ORDER_LIMIT=1.
"""
from __future__ import annotations
import asyncio, json, os, sys
from pathlib import Path

ROOT = Path("/Users/takumiotsuka/Library/Mobile Documents/com~apple~CloudDocs/Desktop/Work/aift/do-x20")
sys.path.insert(0, str(ROOT / "work/empirical-validation/vendor/cognee"))
HERE = ROOT / "work/live-graphiti-agt-cedar"
CORPUS = HERE / "corpus-v4-matched.json"
MODEL = os.getenv("COGNEE_LLM_MODEL", "llama3.1:8b")
_TAG = MODEL.replace(":", "").replace(".", "").replace("/", "")
STATE = HERE / "state" / f"cognee-approachii-{_TAG}"
RESULT = HERE / "results" / f"cognee_approachii_result-{_TAG}.json"
ORDERS = ("A_first", "B_first")
REVOCATIONS = ("revoke_A", "revoke_B")
CASE_LIMIT = int(os.getenv("CASE_LIMIT", "0")) or None
ORDER_LIMIT = int(os.getenv("ORDER_LIMIT", "1")) or None  # Cognee order-invariant: default 1 order
RESUME = os.getenv("LIVE_RESUME") == "1"

os.environ.update({
    "ENABLE_BACKEND_ACCESS_CONTROL": "false", "CACHING": "false", "AUTO_FEEDBACK": "false",
    "COGNEE_SKIP_CONNECTION_TEST": "true", "TELEMETRY_DISABLED": "true", "LOG_LEVEL": "ERROR",
    "LLM_PROVIDER": "ollama", "LLM_MODEL": MODEL, "LLM_ENDPOINT": "http://localhost:11434",
    "LLM_API_KEY": "ollama", "LLM_TEMPERATURE": "0.0",
    "EMBEDDING_PROVIDER": "ollama", "EMBEDDING_MODEL": "nomic-embed-text:latest",
    "EMBEDDING_ENDPOINT": "http://localhost:11434/api/embed", "EMBEDDING_DIMENSIONS": "768",
    "HUGGINGFACE_TOKENIZER": "nomic-ai/nomic-embed-text-v1.5",
})
import cognee  # noqa: E402
from cognee import SearchType  # noqa: E402


def jsonable(v):
    if v is None or isinstance(v, (str, int, float, bool)): return v
    if isinstance(v, dict): return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)): return [jsonable(x) for x in v]
    if hasattr(v, "model_dump"): return jsonable(v.model_dump())
    if hasattr(v, "__dict__"): return {k: jsonable(x) for k, x in vars(v).items() if not k.startswith("_")}
    return str(v)


def contains(value, code): return code.lower() in json.dumps(jsonable(value), default=str).lower()


async def search_ctx(code, dataset):
    return await cognee.search(query_text=code, query_type=SearchType.GRAPH_COMPLETION,
                               datasets=[dataset], only_context=True, top_k=10)


async def run_event(case, revocation, order):
    dataset = f"m2_{case['id']}_{revocation}_{order}".lower()
    specs = [("A", case["source_a"]), ("B", case["source_b"])]
    if order == "B_first":
        specs = list(reversed(specs))
    dataset_id = None; ids = {"A": set(), "B": set()}; seen = set()
    for tag, text in specs:
        res = await cognee.add(text, dataset_name=dataset)
        dataset_id = res.dataset_id
        cur = {r.id for r in await cognee.datasets.list_data(dataset_id)}
        ids[tag] = cur - seen; seen = cur
    await cognee.cognify(datasets=[dataset])

    codes = {k: case["claims"][k]["code"] for k in ("blue", "amber", "green", "joint")}
    before = {k: jsonable(await search_ctx(v, dataset)) for k, v in codes.items()}
    declared = {k: sorted([t for t in ("A", "B") if codes[k] in (case["source_a"] if t == "A" else case["source_b"])]) for k in codes}

    revoked = "A" if revocation == "revoke_A" else "B"
    for aid in ids[revoked]:
        await cognee.datasets.delete_data(dataset_id=dataset_id, data_id=aid)
    after = {k: jsonable(await search_ctx(v, dataset)) for k, v in codes.items()}

    oracle = case["oracle"][revocation]; verdict = {}
    for k, code in codes.items():
        want = oracle[k]; ret = contains(after[k], code)
        verdict[k] = ("leak" if ret else "correct_drop") if want == "drop" else ("correct_keep" if ret else "over_redaction")
    return {"case": case["id"], "system": case["system"], "revocation": revocation, "order": order,
            "codes": codes, "oracle": oracle,
            "before_present": {k: contains(before[k], codes[k]) for k in codes},
            "before_context": {k: json.dumps(before[k])[:400] for k in codes},
            "after_context": {k: json.dumps(after[k])[:400] for k in codes},
            "declared_source": declared,
            "after_retrievable": {k: contains(after[k], codes[k]) for k in codes},
            "verdict": verdict,
            # gate on the three TEST codes only; joint absence is faithful behaviour (F4.1 trap #2).
            "ingest_ok": all(contains(before[k], codes[k]) for k in ("blue", "amber", "green"))}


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
    return {"probe": "approach(ii) cognee, ORIGINAL corpus texts, both revocations", "model": MODEL,
            "n_cases_target": n_cases, "n_events_valid": len(valid), "per_revocation": per,
            "headline": (f"joint leak under revoke_B {jb.get('leak',0)}/{jb.get('n',0)}; "
                         f"green correct_keep under revoke_B {gb.get('correct_keep',0)}/{gb.get('n',0)}")}


async def main():
    corpus = json.loads(CORPUS.read_text())
    if CASE_LIMIT:
        corpus = corpus[:CASE_LIMIT]
    orders = ORDERS[:ORDER_LIMIT] if ORDER_LIMIT else ORDERS
    prior = json.loads(RESULT.read_text()).get("events", []) if (RESUME and RESULT.exists()) else []
    STATE.mkdir(parents=True, exist_ok=True); RESULT.parent.mkdir(parents=True, exist_ok=True)
    cognee.config.set_graph_database_provider("kuzu"); cognee.config.set_vector_db_provider("lancedb")
    cognee.config.data_root_directory(str(STATE / "data")); cognee.config.system_root_directory(str(STATE / "system"))
    if not RESUME:
        await cognee.prune.prune_data(); await cognee.prune.prune_system(metadata=True)
    rows = list(prior)
    done = {(r["case"], r["revocation"], r["order"]) for r in rows if "verdict" in r or r.get("ingest_ok") is False}
    for case in corpus:
        for revocation in REVOCATIONS:
            for order in orders:
                if (case["id"], revocation, order) in done:
                    continue
                try:
                    row = await run_event(case, revocation, order)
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
    asyncio.run(main())
