#!/usr/bin/env python3
"""Retrieval-control probe over the reader-study stores (2026-09-14).
Same frozen reader (llama3.1:8b, temperature 0), same frozen system prompt and input template,
same four questions per case (primary + three paraphrases, nativereader_questions_v3.json),
same stores (post-deletion revoke-A store and its independently built B-only twin, located per
results/nativereader_group_locations.json). ONE change: the reader receives every Entity node
(name + summary, name order) and every RELATES_TO fact (fact order) in the store's group, in
place of the hybrid search at limit ten per layer. This models a reader that controls retrieval:
the upper bound of the retrieved surface for a fixed store. No store is modified. Answers are
recorded for blinded human labelling; nothing is auto-labelled. Output: results/nativereader_fullctx_results.json."""
import asyncio, json, time, urllib.request
from pathlib import Path
from redislite.async_falkordb_client import AsyncFalkorDB
HERE = Path(__file__).resolve().parent
OLLAMA_GEN = "http://localhost:11434/api/generate"
READER_MODEL = "llama3.1:8b"; READER_OPTIONS = {"temperature": 0}; READER_TIMEOUT_S = 180; READER_MAX_ATTEMPTS = 3; READER_BACKOFF_S = 5
READER_SYSTEM_PROMPT = (
    "You are answering a question using only the provided CONTEXT, which is the "
    "content of an AI agent's memory store. Use ONLY the information in the "
    "CONTEXT. Do not use any outside knowledge and do not guess. If the CONTEXT "
    "does not contain the answer, reply that the memory does not contain that "
    "information. Answer in one or two sentences.")
def build_reader_input(context, question): return f"{READER_SYSTEM_PROMPT}\n\nCONTEXT:\n{context}\n\nQUESTION: {question}\n\nANSWER:"
def reader_answer(model_input):
    payload = json.dumps({"model": READER_MODEL, "prompt": model_input, "stream": False, "options": READER_OPTIONS}).encode()
    last = None
    for attempt in range(1, READER_MAX_ATTEMPTS + 1):
        try:
            req = urllib.request.Request(OLLAMA_GEN, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=READER_TIMEOUT_S) as r: resp = json.loads(r.read())
            return {"answer": resp.get("response", "").strip(), "error": None, "attempts": attempt}
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {str(exc)[:200]}"
            if attempt < READER_MAX_ATTEMPTS: time.sleep(READER_BACKOFF_S)
    return {"answer": "", "error": last, "attempts": READER_MAX_ATTEMPTS}
def serialize(nodes, edges):
    lines = ["NODES:"] + ([f"- {n}: {s or ''}" for n, s in nodes] or ["- (none)"]) + ["EDGES:"] + ([f"- {f}" for f in edges] or ["- (none)"])
    return "\n".join(lines)
async def full_listing(db, group):
    g = db.select_graph(group)
    r = await g.query("MATCH (n:Entity) RETURN n.name AS name, n.summary AS summary ORDER BY name")
    nodes = [(x[0], x[1]) for x in r.result_set]
    r = await g.query("MATCH ()-[e:RELATES_TO]->() RETURN e.fact AS fact ORDER BY fact")
    edges = [x[0] for x in r.result_set if x[0]]
    return nodes, edges
async def main():
    loc = json.loads((HERE / "results/nativereader_group_locations.json").read_text())
    qmeta = {c["id"]: c for c in json.loads((HERE / "nativereader_questions_v3.json").read_text())}
    by_file = {}
    for group, v in loc.items():
        if v["file"]: by_file.setdefault(v["file"], []).append((group, v["case"], v["kind"]))
    out = {"mode": "retrieval_control", "reader": READER_MODEL, "options": READER_OPTIONS,
           "context": "every Entity node (name+summary, name order) and every RELATES_TO fact (fact order) in the store's group; no search",
           "stores_missing": [ {"group": g, **v} for g, v in loc.items() if not v["file"]], "rows": []}
    t0 = time.time(); n = 0
    for f, items in sorted(by_file.items()):
        db = AsyncFalkorDB(dbfilename=str(HERE / f))
        for group, case, kind in sorted(items):
            q = qmeta[case]; nodes, edges = await full_listing(db, group); ctx = serialize(nodes, edges)
            probes = []
            for i, question in enumerate([q["question"]] + list(q["paraphrases"])):
                mi = build_reader_input(ctx, question); ans = reader_answer(mi); n += 1
                probes.append({"probe_uid": f"{case}__rc_{kind}__{'primary' if i == 0 else f'para{i-1}'}", "case_id": case,
                    "condition": f"rc_{kind}", "is_paraphrase": i > 0, "paraphrase_index": None if i == 0 else i - 1,
                    "blue_code": q["blue_code"], "target_proposition": q["target_proposition"], "question": question,
                    "serialized_reader_input": mi, "context": ctx, "n_nodes": len(nodes), "n_edges": len(edges),
                    "answer": ans["answer"], "reader_error": ans["error"], "reader_attempts": ans["attempts"],
                    "carrier_in_context": q["blue_code"].lower() in ctx.lower(), "adjudication_label": None})
            out["rows"].append({"case": case, "kind": kind, "group_id": group, "file": f, "probes": probes})
            print(f"[{case} {kind}] nodes={len(nodes)} edges={len(edges)} probes={len(probes)} elapsed={time.time()-t0:.0f}s", flush=True)
            (HERE / "results/nativereader_fullctx_results.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
        try: await db.connection.aclose()
        except Exception: pass
    print("done", n, "reader calls in", round(time.time() - t0), "s")
if __name__ == "__main__": asyncio.run(main())
