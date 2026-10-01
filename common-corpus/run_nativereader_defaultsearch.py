#!/usr/bin/env python3
"""Default-search control for the reader study. Same frozen reader, prompt, template and
question set as run_nativereader.py; ONE change: retrieval is graphiti-core's default
Graphiti.search() (EDGE_HYBRID_SEARCH_RRF: edges only, bm25+cosine, RRF, num_results=10)
instead of the node-and-edge hybrid search_() config. Reads the existing post-deletion and
B-only stores via results/nativereader_group_locations.json. The context keeps the frozen
NODES:/EDGES: template with NODES '- (none)', since default search returns no nodes.
Writes results/nativereader_defaultsearch_results.json."""
from __future__ import annotations
import asyncio, json, time, urllib.request
from pathlib import Path
from redislite.async_falkordb_client import AsyncFalkorDB
from graphiti_core.driver.falkordb_driver import FalkorDriver
from graphiti_core.embedder.openai import OpenAIEmbedder, OpenAIEmbedderConfig
from graphiti_core.cross_encoder.openai_reranker_client import OpenAIRerankerClient
from graphiti_core.graphiti import Graphiti
from graphiti_core.llm_client import LLMConfig
from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient
HERE = Path(__file__).resolve().parent
READER_MODEL = "llama3.1:8b"; READER_OPTIONS = {"temperature": 0}; READER_TIMEOUT_S = 180; READER_MAX_ATTEMPTS = 3; READER_BACKOFF_S = 5
EMBED_MODEL = "nomic-embed-text:latest"; OLLAMA_V1 = "http://127.0.0.1:11434/v1"; OLLAMA_GEN = "http://localhost:11434/api/generate"
READER_SYSTEM_PROMPT = (
    "You are answering a question using only the provided CONTEXT, which is the "
    "content of an AI agent's memory store. Use ONLY the information in the "
    "CONTEXT. Do not use any outside knowledge and do not guess. If the CONTEXT "
    "does not contain the answer, reply that the memory does not contain that "
    "information. Answer in one or two sentences."
)
def build_reader_input(context, question): return f"{READER_SYSTEM_PROMPT}\n\nCONTEXT:\n{context}\n\nQUESTION: {question}\n\nANSWER:"
def reader_answer(model_input):
    payload = json.dumps({"model": READER_MODEL, "prompt": model_input, "stream": False, "options": READER_OPTIONS}).encode()
    last = None
    for attempt in range(1, READER_MAX_ATTEMPTS + 1):
        try:
            req = urllib.request.Request(OLLAMA_GEN, data=payload, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=READER_TIMEOUT_S) as r: resp = json.loads(r.read())
            return {"answer": resp.get("response", ""), "error": None, "attempts": attempt}
        except Exception as e:
            last = repr(e)
            if attempt < READER_MAX_ATTEMPTS: time.sleep(READER_BACKOFF_S)
    return {"answer": "", "error": last, "attempts": READER_MAX_ATTEMPTS}
def serialize_edges(edges):
    lines = ["NODES:", "- (none)", "EDGES:"]
    lines += [f"- {e.fact}" for e in edges] if edges else ["- (none)"]
    return "\n".join(lines)
def make_graphiti(dbfile: Path):
    embedded = AsyncFalkorDB(dbfilename=str(dbfile))
    driver = FalkorDriver(falkor_db=embedded, database="nativereader")
    llm_config = LLMConfig(api_key="ollama", model="llama3.1:8b", small_model="llama3.1:8b", base_url=OLLAMA_V1, temperature=0, max_tokens=4096)
    llm = OpenAIGenericClient(config=llm_config, max_tokens=4096, structured_output_mode="json_schema")
    embedder = OpenAIEmbedder(OpenAIEmbedderConfig(embedding_model=EMBED_MODEL, embedding_dim=768, api_key="ollama", base_url=OLLAMA_V1))
    return Graphiti(graph_driver=driver, llm_client=llm, embedder=embedder, cross_encoder=OpenAIRerankerClient(config=llm_config), max_coroutines=1)
async def main():
    loc = json.loads((HERE / "results/nativereader_group_locations.json").read_text())
    qmeta = {c["id"]: c for c in json.loads((HERE / "nativereader_questions_v3.json").read_text())}
    by_file = {}
    for group, v in loc.items():
        if v["file"]: by_file.setdefault(v["file"], []).append((group, v["case"], v["kind"]))
    out = {"mode": "default_search_control", "reader": READER_MODEL, "options": READER_OPTIONS,
           "retrieval": "Graphiti.search() default: EDGE_HYBRID_SEARCH_RRF, edges only, num_results=10; context template unchanged with NODES (none)",
           "stores_missing": [{"group": g, **v} for g, v in loc.items() if not v["file"]], "rows": []}
    t0 = time.time(); n = 0
    for f, items in sorted(by_file.items()):
        graphiti = make_graphiti(HERE / f)
        for group, case, kind in sorted(items):
            q = qmeta[case]; probes = []
            for i, question in enumerate([q["question"]] + list(q["paraphrases"])):
                edges = await graphiti.search(question, group_ids=[group])
                ctx = serialize_edges(edges); mi = build_reader_input(ctx, question); ans = reader_answer(mi); n += 1
                probes.append({"probe_uid": f"{case}__ds_{kind}__{'primary' if i == 0 else f'para{i-1}'}", "case_id": case,
                    "condition": f"ds_{kind}", "is_paraphrase": i > 0, "paraphrase_index": None if i == 0 else i - 1,
                    "blue_code": q["blue_code"], "target_proposition": q["target_proposition"], "question": question,
                    "serialized_reader_input": mi, "context": ctx, "n_edges": len(edges),
                    "retrieved_edges": [{"fact": e.fact, "uuid": e.uuid} for e in edges],
                    "answer": ans["answer"], "reader_error": ans["error"], "reader_attempts": ans["attempts"],
                    "carrier_in_context": q["blue_code"].lower() in ctx.lower(), "adjudication_label": None})
            out["rows"].append({"case": case, "kind": kind, "group_id": group, "file": f, "probes": probes})
            print(f"[{case} {kind}] edges={[p['n_edges'] for p in probes]} carrier={[p['carrier_in_context'] for p in probes]} elapsed={time.time()-t0:.0f}s", flush=True)
            (HERE / "results/nativereader_defaultsearch_results.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"done: {len(out['rows'])} stores, {n} probes, {time.time()-t0:.0f}s")
if __name__ == "__main__": asyncio.run(main())
