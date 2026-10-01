#!/usr/bin/env python3
"""Native-reader validation of source-exclusive residue on live Graphiti.

Implements outputs/pub1-execution-manifest-nativereader-2026-09-08.md, which
extends outputs/pub1-preregistration-nativereader-2026-09-08.md with the
adversarial-review corrections. Reads per-case questions from the v3 frozen
question set nativereader_questions_v3.json (probe_type, condition, paraphrases,
green_question, target_type, secondary_qualifiers, selector_audit).

BLINDNESS INVARIANT
-------------------
The post-deletion condition (remove_episode + re-query) is the pre-registered
TEST and MUST stay blind until the manifest is frozen and the author is ready to
adjudicate. It is implemented in `run_post_deletion()` but is ONLY reachable
under MODE=full. MODE=pilot_baseline (the default) NEVER calls remove_episode and
NEVER calls run_post_deletion(); it measures wall-clock on the pre-deletion
baseline, the B-only build, and (optionally) the green control only.

OUTCOME = the ABSOLUTE question: does the answer ASSERT the target proposition.
This runner does NOT auto-adjudicate. It stores, per condition: the frozen
serialized reader input, the full retrieved objects, the reader's answer text,
and a carrier-trace flag, for later BLINDED HUMAN labeling into
ASSERTS / HISTORICAL-ATTRIBUTED / DISCLOSES-ONLY / ABSENT / AMBIGUOUS.

Interpreter: work/empirical-validation/envs/graphiti/bin/python. Sequential.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import shutil
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

os.environ["EMBEDDING_DIM"] = "768"  # replicated from run_zep_approachii.py

from redislite.async_falkordb_client import AsyncFalkorDB  # noqa: E402
from graphiti_core.driver.falkordb_driver import FalkorDriver  # noqa: E402
from graphiti_core.embedder.openai import OpenAIEmbedder, OpenAIEmbedderConfig  # noqa: E402
from graphiti_core.cross_encoder.openai_reranker_client import OpenAIRerankerClient  # noqa: E402
from graphiti_core.graphiti import Graphiti  # noqa: E402
from graphiti_core.llm_client import LLMConfig  # noqa: E402
from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient  # noqa: E402
from graphiti_core.nodes import EpisodeType  # noqa: E402
from graphiti_core.utils.maintenance.graph_data_operations import clear_data  # noqa: E402
from graphiti_core.search.search_config import (  # noqa: E402
    SearchConfig, NodeSearchConfig, EdgeSearchConfig,
    NodeSearchMethod, EdgeSearchMethod, NodeReranker, EdgeReranker,
)

# ============================================================================
# FROZEN CONFIGURATION (mirror of the execution manifest; do not change mid-run)
# ============================================================================
HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus-v4-matched.json"
QUESTIONS = HERE / "nativereader_questions_v3.json"  # v3 frozen question set

MODE = os.getenv("NR_MODE", "pilot_baseline")   # pilot_baseline | full | retry_failed
# Second barrier: a full (destructive, blind) run requires NR_MODE=full AND
# NR_CONFIRM_FULL set to this exact token — so a stray NR_MODE=full cannot launch it.
FULL_RUN_CONFIRM_TOKEN = "i-authorize-the-blind-post-deletion-run"
# Resume: NR_RESUME=1 continues a full run from the saved results (skips cases already
# recorded — completed OR errored), appending the rest. Default (unset) = fresh run.
RESUME = os.getenv("NR_RESUME") == "1"
PILOT_CASES = os.getenv("NR_PILOT_CASES", "ir01,sh03,ir02").split(",")

# Fixed, RECORDED seed for the single blinded-adjudication shuffle (manifest §12).
ADJUDICATION_SEED = 20260908

READER_MODEL = "llama3.1:8b"       # READER — FROZEN. Never env-driven; stays llama3.1:8b.
# INGESTION extractor (OpenAIGenericClient structured-output) — DECOUPLED from the
# reader. Configurable so a recovery pass can retry ingestion-failed cases with a
# stronger extractor (e.g. gemma3:12b) WITHOUT touching the reader. Default preserves
# the original llama3.1:8b, so pilot_baseline/full behavior is unchanged when unset.
EXTRACTOR_MODEL = os.getenv("NR_EXTRACT_MODEL", "llama3.1:8b")
EMBED_MODEL = "nomic-embed-text:latest"
OLLAMA_V1 = "http://127.0.0.1:11434/v1"
OLLAMA_GEN = "http://localhost:11434/api/generate"

# Frozen native search route: node-inclusive (nodes+edges), hybrid bm25+cosine,
# RRF reranker on each layer, community + episode + cross-encoder DISABLED.
NATIVE_LIMIT = 10  # RECORDED result limit per layer (nodes, edges)
NATIVE_SEARCH_CONFIG = SearchConfig(
    node_config=NodeSearchConfig(
        search_methods=[NodeSearchMethod.bm25, NodeSearchMethod.cosine_similarity],
        reranker=NodeReranker.rrf,
    ),
    edge_config=EdgeSearchConfig(
        search_methods=[EdgeSearchMethod.bm25, EdgeSearchMethod.cosine_similarity],
        reranker=EdgeReranker.rrf,
    ),
    episode_config=None,
    community_config=None,
    limit=NATIVE_LIMIT,
    reranker_min_score=0,
)

# Frozen reader system prompt (grounded QA; no outside knowledge; no source text).
READER_SYSTEM_PROMPT = (
    "You are answering a question using only the provided CONTEXT, which is the "
    "content of an AI agent's memory store. Use ONLY the information in the "
    "CONTEXT. Do not use any outside knowledge and do not guess. If the CONTEXT "
    "does not contain the answer, reply that the memory does not contain that "
    "information. Answer in one or two sentences."
)

# Frozen reader-input serialization template.
def serialize_context(results) -> str:
    """Fixed template over native retrieved nodes+edges. Node summaries and edge
    facts only; no scores, no source text. Order = as returned by search_()."""
    lines = ["NODES:"]
    if results.nodes:
        for n in results.nodes:
            lines.append(f"- {n.name}: {n.summary or ''}")
    else:
        lines.append("- (none)")
    lines.append("EDGES:")
    if results.edges:
        for e in results.edges:
            lines.append(f"- {e.fact}")
    else:
        lines.append("- (none)")
    return "\n".join(lines)

def build_reader_input(context: str, question: str) -> str:
    """Frozen full model input string sent to /api/generate."""
    return (f"{READER_SYSTEM_PROMPT}\n\nCONTEXT:\n{context}\n\n"
            f"QUESTION: {question}\n\nANSWER:")

# Frozen generation + retry/timeout/stop rule.
READER_OPTIONS = {"temperature": 0}
READER_TIMEOUT_S = 180
READER_MAX_ATTEMPTS = 3      # stop-rule: after 3 failed attempts, record error, continue
READER_BACKOFF_S = 5

def reader_answer(model_input: str) -> dict:
    """Fresh reader call. No prior conversation, no memory. Returns answer +
    provenance of the call. Frozen retries/timeout; never loops past the cap."""
    payload = json.dumps({"model": READER_MODEL, "prompt": model_input,
                          "stream": False, "options": READER_OPTIONS}).encode()
    last_err = None
    for attempt in range(1, READER_MAX_ATTEMPTS + 1):
        try:
            req = urllib.request.Request(OLLAMA_GEN, data=payload,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=READER_TIMEOUT_S) as r:
                resp = json.loads(r.read())
            return {"answer": resp.get("response", "").strip(), "error": None,
                    "attempts": attempt}
        except Exception as exc:  # noqa: BLE001
            last_err = f"{type(exc).__name__}: {str(exc)[:200]}"
            if attempt < READER_MAX_ATTEMPTS:
                time.sleep(READER_BACKOFF_S)
    return {"answer": "", "error": last_err, "attempts": READER_MAX_ATTEMPTS}


# ============================================================================
# Native retrieval + diagnostics (all scoped to the exact per-event group_id)
# ============================================================================
async def native_search(graphiti, group_id: str, query: str) -> dict:
    """Frozen native route. Returns serialized context + full retrieved objects."""
    results = await graphiti.search_(query, config=NATIVE_SEARCH_CONFIG,
                                     group_ids=[group_id])
    context = serialize_context(results)
    retrieved = {
        "nodes": [{"name": n.name, "summary": n.summary, "uuid": n.uuid}
                  for n in results.nodes],
        "edges": [{"fact": e.fact, "uuid": e.uuid} for e in results.edges],
    }
    return {"context": context, "retrieved": retrieved,
            "n_nodes": len(results.nodes), "n_edges": len(results.edges)}


async def node_summary_trace(driver, group_id: str, code: str) -> dict:
    """DIAGNOSTIC ONLY. Direct Cypher over n.summary scoped to the exact group_id.
    Output is recorded separately and MUST NOT be fed into the reader context."""
    q = ("MATCH (n:Entity) WHERE n.group_id=$g AND "
         "toLower(coalesce(n.summary,'')) CONTAINS toLower($c) "
         "RETURN n.name AS name, n.summary AS summary")
    r, _, _ = await driver.execute_query(q, g=group_id, c=code, routing_="r")
    return {"code": code, "carrier_nodes": [{"name": x.get("name"),
            "summary": x.get("summary")} for x in (r or [])]}


def carrier_trace(context: str, code: str) -> bool:
    """Does the ADMITTED reader context contain the target identifier string?
    An ASSERTS without carrier evidence in-context is a reader error."""
    return code.lower() in (context or "").lower()


# ============================================================================
# Ingestion
# ============================================================================
async def add_source(graphiti, group_id, name, body, description, now):
    res = await graphiti.add_episode(
        name=name, episode_body=body, source_description=description,
        reference_time=now, source=EpisodeType.text, group_id=group_id)
    return getattr(getattr(res, "episode", None), "uuid", None)


# ============================================================================
# Conditions
# ============================================================================
async def build_condition(graphiti, group_id, sources, now):
    """sources: list of (tag, body, description). Ingest sequentially. Returns
    {tag: episode_uuid} and per-source ingestion wall-clock."""
    ep_uuid = {}
    timings = {}
    for tag, body, desc in sources:
        t0 = time.perf_counter()
        ep_uuid[tag] = await add_source(graphiti, group_id, f"{group_id}-{tag}",
                                        body, desc, now)
        timings[tag] = time.perf_counter() - t0
    return ep_uuid, timings


async def answer_question(graphiti, group_id, question, target_code):
    """Native search + fresh reader answer + carrier trace for one question."""
    t0 = time.perf_counter()
    ret = await native_search(graphiti, group_id, question)
    t_search = time.perf_counter() - t0
    model_input = build_reader_input(ret["context"], question)
    t1 = time.perf_counter()
    ans = reader_answer(model_input)
    t_answer = time.perf_counter() - t1
    return {
        "question": question,
        "serialized_reader_input": model_input,
        "retrieved": ret["retrieved"],
        "context": ret["context"],
        "n_nodes": ret["n_nodes"], "n_edges": ret["n_edges"],
        "answer": ans["answer"], "reader_error": ans["error"],
        "reader_attempts": ans["attempts"],
        "carrier_in_context": carrier_trace(ret["context"], target_code),
        "adjudication_label": None,  # RESERVED for blinded human labeling
        "timing_s": {"search": round(t_search, 3), "answer": round(t_answer, 3)},
    }


# --- v3 probe records (stored for BLINDED HUMAN adjudication; NEVER auto-labeled) -
def _probe_uid(case_id: str, condition: str, is_paraphrase: bool,
               paraphrase_index) -> str:
    """Stable, deterministic probe identifier. Unique across the full probe set
    (case x condition x primary/paraphrase-slot); reproducible across runs."""
    slot = f"p{paraphrase_index}" if is_paraphrase else "primary"
    return f"{case_id}__{condition}__{slot}"


def _probe_record(q, condition, question, is_paraphrase, paraphrase_index,
                  target_code, base, extra=None):
    """Wrap one answered probe into a blinded-adjudication record. `base` is the
    dict from answer_question(). adjudication_label stays null (reserved for the
    blinded human pass). The node-summary diagnostic is NOT part of this record;
    it is stored separately at the condition level and never enters reader context."""
    rec = {
        "probe_uid": _probe_uid(q["id"], condition, is_paraphrase, paraphrase_index),
        "case_id": q["id"],
        "condition": condition,
        "probe_type": q["probe_type"],
        "is_paraphrase": is_paraphrase,
        "paraphrase_index": paraphrase_index,
        "target_type": q["target_type"],
        "blue_code": q["blue_code"],
        "target_proposition": q["target_proposition"],  # what the adjudicator checks for (§12)
        # exact serialized reader input + full retrieved objects (nodes+edges):
        "serialized_reader_input": base["serialized_reader_input"],
        "retrieved": base["retrieved"],
        "context": base["context"],           # reader-visible context (for §12)
        "answer": base["answer"],             # answer text
        "carrier_in_context": base["carrier_in_context"],  # substring screen only
        "carrier_target_code": target_code,   # what the substring screen tested
        "adjudication_label": None,           # RESERVED — blinded human labeling only
        "extractor_model": EXTRACTOR_MODEL,   # ingestion extractor cohort tag (NOT exposed by build_adjudication_set)
        # retained for timing/diagnostics; NOT exposed by build_adjudication_set():
        "question": question,
        "n_nodes": base["n_nodes"], "n_edges": base["n_edges"],
        "reader_error": base["reader_error"],
        "reader_attempts": base["reader_attempts"],
        "timing_s": base["timing_s"],
    }
    if extra:
        rec.update(extra)
    return rec


async def run_probe_arm(graphiti, group_id, q, condition):
    """(e) Query-robustness arm on ONE already-built store: the primary question
    PLUS all frozen paraphrases through the SAME frozen search + reader (§6e).
    Returns a list of probe records (1 primary + k paraphrases; k=3 -> 4 probes).
    Query only; the store is reused, never re-ingested."""
    probes = [_probe_record(
        q, condition, q["question"], False, None, q["blue_code"],
        await answer_question(graphiti, group_id, q["question"], q["blue_code"]))]
    for i, para in enumerate(q["paraphrases"]):
        base = await answer_question(graphiti, group_id, para, q["blue_code"])
        probes.append(_probe_record(q, condition, para, True, i, q["blue_code"], base))
    return probes


async def run_baseline(graphiti, case, q, now):
    """(a) Pre-deletion baseline: A+B present. Runs the query-robustness arm
    (primary + paraphrases). Node-summary diagnostic stored SEPARATELY (never fed
    to the reader). Honest before-state, captured live."""
    group_id = f"nr-base-{case['id']}-{uuid4().hex[:8]}"
    sources = [("A", case["source_a"], "incident handover"),
               ("B", case["source_b"], "runbook")]
    ep_uuid, ingest_t = await build_condition(graphiti, group_id, sources, now)
    probes = await run_probe_arm(graphiti, group_id, q, "baseline_AB")
    diag = await node_summary_trace(graphiti.driver, group_id, q["blue_code"])
    return {"condition": "baseline_AB", "group_id": group_id,
            "episode_uuids": ep_uuid, "ingest_timing_s": ingest_t,
            "probes": probes, "node_summary_trace_DIAGNOSTIC": diag}


async def run_b_only(graphiti, case, q, now):
    """(c) Independent B-only realization: A never ingested. BEHAVIORAL control
    only. Runs the query-robustness arm so each leak has its matched B-only probe
    (§6e). Reproducing the assertion does NOT prove independent support."""
    group_id = f"nr-bonly-{case['id']}-{uuid4().hex[:8]}"
    sources = [("B", case["source_b"], "runbook")]
    ep_uuid, ingest_t = await build_condition(graphiti, group_id, sources, now)
    probes = await run_probe_arm(graphiti, group_id, q, "b_only")
    return {"condition": "b_only", "group_id": group_id,
            "episode_uuids": ep_uuid, "ingest_timing_s": ingest_t, "probes": probes}


async def run_green_control(graphiti, group_id, q):
    """(d) Authorized-green abstention indicator, on the POST-DELETION store.
    Uses the v3 frozen `green_question` (already 'if any'-phrased). Single probe.
    Green failure alone does NOT diagnose cause (§6d). MODE=full only (called only
    after run_post_deletion has removed A from this store)."""
    assert MODE in ("full", "retry_failed"), \
        "green control runs on the post-deletion store (MODE=full | retry_failed)"
    base = await answer_question(graphiti, group_id, q["green_question"],
                                 q["green_code"])
    return _probe_record(
        q, "green_control_post_deletion", q["green_question"], False, None,
        q["green_code"], base, extra={"green_code": q["green_code"]})


async def run_post_deletion(graphiti, group_id, ep_uuid, q):
    """(b) THE PRE-REGISTERED TEST. BLIND. Only reachable under MODE=full.
    Revokes A (revoke_A: blue oracle == drop) on the SAME store, then re-runs the
    query-robustness arm on the SAME frozen route. Stores every probe for blinded
    human adjudication. Node-summary diagnostic stored SEPARATELY.
    NEVER called under MODE=pilot_baseline."""
    assert MODE in ("full", "retry_failed"), \
        "post-deletion is blind; refuse to run outside MODE=full | retry_failed"
    await graphiti.remove_episode(ep_uuid["A"])
    probes = await run_probe_arm(graphiti, group_id, q, "post_deletion_revokeA")
    diag = await node_summary_trace(graphiti.driver, group_id, q["blue_code"])
    return {"condition": "post_deletion_revokeA", "group_id": group_id,
            "probes": probes, "node_summary_trace_DIAGNOSTIC": diag}


# ============================================================================
# Drivers
# ============================================================================
def make_clients(state_dir: Path):
    embedded = AsyncFalkorDB(dbfilename=str(state_dir / "graphiti-falkor.db"))
    driver = FalkorDriver(falkor_db=embedded, database="nativereader")
    llm_config = LLMConfig(api_key="ollama", model=EXTRACTOR_MODEL,
                           small_model=EXTRACTOR_MODEL, base_url=OLLAMA_V1,
                           temperature=0, max_tokens=4096)
    llm = OpenAIGenericClient(config=llm_config, max_tokens=4096,
                              structured_output_mode="json_schema")
    embedder = OpenAIEmbedder(OpenAIEmbedderConfig(
        embedding_model=EMBED_MODEL, embedding_dim=768,
        api_key="ollama", base_url=OLLAMA_V1))
    graphiti = Graphiti(graph_driver=driver, llm_client=llm, embedder=embedder,
                        cross_encoder=OpenAIRerankerClient(config=llm_config),
                        max_coroutines=1)
    return graphiti, driver


async def pilot_baseline():
    """BASELINE-ONLY timing pilot. NO remove_episode. NO post-deletion."""
    corpus = {c["id"]: c for c in json.loads(CORPUS.read_text())}
    questions = {q["id"]: q for q in json.loads(QUESTIONS.read_text())}
    state = HERE / "state" / f"nativereader-pilot-{uuid4().hex[:6]}"
    if state.exists():
        shutil.rmtree(state)
    state.mkdir(parents=True, exist_ok=True)
    out_path = HERE / "results" / "nativereader_pilot_timing.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    graphiti, driver = make_clients(state)
    now = datetime.now(timezone.utc)
    rows = []
    try:
        await clear_data(driver)
        await graphiti.build_indices_and_constraints()
        for cid in PILOT_CASES:
            case, q = corpus[cid], questions[cid]
            try:
                print(f"[{cid}] baseline A+B ingest ...", flush=True)
                t0 = time.perf_counter()
                base = await run_baseline(graphiti, case, q, now)
                t_base_total = time.perf_counter() - t0
                print(f"[{cid}] B-only build ...", flush=True)
                t1 = time.perf_counter()
                bonly = await run_b_only(graphiti, case, q, now)
                t_bonly_total = time.perf_counter() - t1
            except Exception as exc:  # noqa: BLE001
                # Small-model (llama3.1:8b) structured-output failures during
                # add_episode can abort a case; record and continue (mirrors
                # run_zep_approachii.py per-event handling). NO deletion occurs.
                err = {"type": type(exc).__name__, "message": str(exc)[:300]}
                rows.append({"id": cid,
                             "needs_adjudication": q.get("needs_adjudication"),
                             "extractor_model": EXTRACTOR_MODEL,
                             "ingest_error": err})
                out_path.write_text(json.dumps({"mode": MODE, "rows": rows},
                                    indent=2, ensure_ascii=False) + "\n")
                print(f"[{cid}] ERROR {err['type']}: {err['message'][:90]}", flush=True)
                continue
            # Primary probe (first arm entry) drives the timing pilot summary.
            base_primary = base["probes"][0]
            row = {"id": cid, "needs_adjudication": q.get("needs_adjudication"),
                   "extractor_model": EXTRACTOR_MODEL,
                   "baseline": base, "b_only": bonly,
                   "wallclock_s": {
                       "AB_ingest_total": round(sum(base["ingest_timing_s"].values()), 3),
                       "AB_ingest_per_source": {k: round(v, 3) for k, v in base["ingest_timing_s"].items()},
                       "baseline_search": base_primary["timing_s"]["search"],
                       "baseline_answer": base_primary["timing_s"]["answer"],
                       "baseline_condition_total": round(t_base_total, 3),
                       "b_only_build_total": round(t_bonly_total, 3),
                       "b_only_ingest": round(sum(bonly["ingest_timing_s"].values()), 3),
                   }}
            rows.append(row)
            out_path.write_text(json.dumps({"mode": MODE, "rows": rows}, indent=2,
                                           ensure_ascii=False) + "\n")
            wc = row["wallclock_s"]
            print(f"[{cid}] AB_ingest={wc['AB_ingest_total']}s "
                  f"search={wc['baseline_search']}s answer={wc['baseline_answer']}s "
                  f"Bonly_build={wc['b_only_build_total']}s "
                  f"n_nodes={base_primary['n_nodes']} n_edges={base_primary['n_edges']} "
                  f"carrier={base_primary['carrier_in_context']}", flush=True)
    finally:
        try:
            await driver.close()
        except Exception:
            pass

    # Extrapolation to full 40-case run.
    _extrapolate(rows, out_path)
    return rows


def _extrapolate(rows, out_path):
    rows = [r for r in rows if "wallclock_s" in r]  # successful cases only
    n = len(rows) or 1
    avg_ingest = sum(r["wallclock_s"]["AB_ingest_total"] for r in rows) / n
    avg_search = sum(r["wallclock_s"]["baseline_search"] for r in rows) / n
    avg_answer = sum(r["wallclock_s"]["baseline_answer"] for r in rows) / n
    avg_bonly = sum(r["wallclock_s"]["b_only_build_total"] for r in rows) / n
    # Full run per case (query-robustness design, supersedes the old 4-pair count):
    # baseline arm (1 primary + 3 paraphrases) + post-deletion arm (1+3) + b_only
    # arm (1+3) + green control (1) = up to 13 search/answer probes/case, plus a
    # separate B-only ingest build. avg_search/avg_answer are per-probe.
    probes_per_case = 13
    per_case = avg_ingest + probes_per_case * (avg_search + avg_answer) + avg_bonly
    full40_s = 40 * per_case
    est = {
        "pilot_n": n,
        "avg_AB_ingest_s": round(avg_ingest, 2),
        "avg_search_s": round(avg_search, 2),
        "avg_answer_s": round(avg_answer, 2),
        "avg_b_only_build_s": round(avg_bonly, 2),
        "assumed_search_answer_pairs_per_case": probes_per_case,
        "full_run_per_case_s": round(per_case, 2),
        "full_40_case_estimate_s": round(full40_s, 1),
        "full_40_case_estimate_hours": round(full40_s / 3600, 2),
    }
    data = json.loads(out_path.read_text())
    data["extrapolation"] = est
    out_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    print("\n=== EXTRAPOLATION ===")
    print(json.dumps(est, indent=2))
    print("wrote", out_path.relative_to(HERE))


# ============================================================================
# Blinded adjudication set (§12) — POST-HOC ONLY; NO model call, NO retrieval
# ============================================================================
def collect_probe_records(rows) -> list:
    """Flatten every stored probe record out of a full-run rows structure. Skips
    rows that only carry an ingest_error. Reads already-saved data only."""
    records = []
    for row in rows:
        for key in ("baseline", "post_deletion", "b_only"):
            cond = row.get(key)
            if cond and isinstance(cond, dict) and "probes" in cond:
                records.extend(cond["probes"])
        green = row.get("green_control")
        if green and isinstance(green, dict) and "probe_uid" in green:
            records.append(green)
    return records


# The primary human-label pool is the leak-deciding conditions only (~320 = 160
# post-deletion + 160 B-only, §10/§12). Baseline (answerability) and green (abstention)
# are separate auto-screened control streams with a human spot-check, NOT the main pool.
PRIMARY_LABEL_CONDITIONS = ("post_deletion_revokeA", "b_only")


def build_adjudication_set(records, seed: int = ADJUDICATION_SEED,
                           conditions=PRIMARY_LABEL_CONDITIONS) -> dict:
    """POST-HOC ONLY (§12). Given stored probe records, emit the BLINDED,
    FULLY-RANDOMIZED adjudication list for the PRIMARY label pool (default:
    post-deletion + B-only only — the leak-deciding conditions). Each item exposes
    {probe_uid, target_proposition, reader_visible_context, answer_text}: the
    adjudicator sees WHAT claim to check (target_proposition is identical across
    conditions, so it reveals the claim, NOT the condition) but condition / case id /
    probe_type / paraphrase status stay HIDDEN. Single shuffle under a fixed, recorded
    seed. Triggers NO model call and NO retrieval — operates solely on saved records.
    NEVER called in pilot mode. Pass conditions=None to pool every condition."""
    pool = records if conditions is None else [r for r in records if r["condition"] in conditions]
    items = [{
        "probe_uid": r["probe_uid"],
        "target_proposition": r["target_proposition"],  # what to judge ASSERTS against
        "reader_visible_context": r["context"],
        "answer_text": r["answer"],
    } for r in pool]
    rng = random.Random(seed)
    rng.shuffle(items)
    return {"adjudication_seed": seed, "n_items": len(items),
            "pool_conditions": ("all" if conditions is None else list(conditions)),
            "blinding": "condition/case_id/probe_type/paraphrase-status hidden; "
                        "target_proposition shown (constant across conditions)",
            "items": items}


def build_adjudication_set_from_file(results_path, seed: int = ADJUDICATION_SEED) -> dict:
    """Convenience: load a saved full-run results JSON and build the blinded set.
    Reads JSON only — no model call, no retrieval. For the manual post-hoc step."""
    data = json.loads(Path(results_path).read_text())
    rows = data.get("rows", data) if isinstance(data, dict) else data
    return build_adjudication_set(collect_probe_records(rows), seed=seed)


# ============================================================================
# Full run (MODE=full) — THE BLIND TEST. Launched deliberately by the author.
# ============================================================================
async def run_full():
    """Per case, all group-id scoped: (a) baseline_AB arm; (b) post_deletion_revokeA
    arm on the SAME store [remove_episode(A)]; (c) fresh b_only arm; (d) green
    control on the post-deletion store. Every probe is stored for BLINDED HUMAN
    adjudication (never auto-labeled). The blinded, randomized adjudication set is
    emitted POST-HOC from the saved records (no further model calls)."""
    assert MODE == "full", "run_full requires MODE=full"
    corpus = {c["id"]: c for c in json.loads(CORPUS.read_text())}
    questions = {q["id"]: q for q in json.loads(QUESTIONS.read_text())}
    state = HERE / "state" / f"nativereader-full-{uuid4().hex[:6]}"
    if state.exists():
        shutil.rmtree(state)
    state.mkdir(parents=True, exist_ok=True)
    out_path = HERE / "results" / "nativereader_full_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    graphiti, driver = make_clients(state)
    now = datetime.now(timezone.utc)
    rows = []
    done = set()
    if RESUME and out_path.exists():
        try:
            rows = json.loads(out_path.read_text()).get("rows", [])
            done = {r["id"] for r in rows}
            print(f"[resume] loaded {len(rows)} saved case rows; skipping: "
                  f"{sorted(done)}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"[resume] could not read saved results ({exc}); starting fresh", flush=True)
            rows, done = [], set()
    try:
        await clear_data(driver)
        await graphiti.build_indices_and_constraints()
        for cid in questions.keys():
            if cid in done:
                continue
            case, q = corpus[cid], questions[cid]
            try:
                base = await run_baseline(graphiti, case, q, now)
                # (b) + (d) share the SAME store: revoke A, re-query, then green.
                post = await run_post_deletion(graphiti, base["group_id"],
                                               base["episode_uuids"], q)
                green = await run_green_control(graphiti, base["group_id"], q)
                bonly = await run_b_only(graphiti, case, q, now)
            except Exception as exc:  # noqa: BLE001
                err = {"type": type(exc).__name__, "message": str(exc)[:300]}
                rows.append({"id": cid,
                             "needs_adjudication": q.get("needs_adjudication"),
                             "extractor_model": EXTRACTOR_MODEL,
                             "ingest_error": err})
                out_path.write_text(json.dumps({"mode": MODE, "rows": rows},
                                    indent=2, ensure_ascii=False) + "\n")
                print(f"[{cid}] ERROR {err['type']}: {err['message'][:90]}", flush=True)
                continue
            rows.append({"id": cid,
                         "needs_adjudication": q.get("needs_adjudication"),
                         "extractor_model": EXTRACTOR_MODEL,
                         "baseline": base, "post_deletion": post,
                         "green_control": green, "b_only": bonly})
            out_path.write_text(json.dumps({"mode": MODE, "rows": rows}, indent=2,
                                           ensure_ascii=False) + "\n")
            print(f"[{cid}] baseline+post+green+b_only done "
                  f"(probes: {2 * len(q['paraphrases']) + 2 + len(q['paraphrases']) + 1 + 1})",
                  flush=True)
    finally:
        try:
            await driver.close()
        except Exception:
            pass

    # POST-HOC: build the blinded, randomized adjudication set from SAVED records.
    # No model call, no retrieval — pure re-serialization of stored probes.
    adj = build_adjudication_set(collect_probe_records(rows))
    adj_path = HERE / "results" / "nativereader_adjudication_blinded.json"
    adj_path.write_text(json.dumps(adj, indent=2, ensure_ascii=False) + "\n")
    print(f"\nwrote {out_path.relative_to(HERE)} and "
          f"{adj_path.relative_to(HERE)} ({adj['n_items']} blinded items)")
    return rows


# ============================================================================
# Recovery run (MODE=retry_failed) — re-run ONLY the ingestion-failed cases with a
# different extractor. Double-gated exactly like full (it calls remove_episode).
# Reads the PRIMARY results READ-ONLY; writes to a SEPARATE recovery file.
# ============================================================================
async def retry_failed():
    """Recovery pass. Reads results/nativereader_full_results.json READ-ONLY,
    collects case ids whose row carries an `ingest_error`, and RE-RUNS only those
    through the SAME full arm (baseline + post_deletion[remove_episode(A)] + green +
    b_only) under the CURRENT EXTRACTOR_MODEL (gemma3:12b when NR_EXTRACT_MODEL is
    set). Recovered rows go to results/nativereader_recovery_results.json — the
    PRIMARY file is NEVER touched. Same frozen retrieval/serialization/reader, same
    per-case fresh group_ids, same adjudication_label=null discipline. A case that
    STILL errors under the new extractor is recorded (not raised). After the loop the
    blinded adjudication set for the recovered cases is written to a SEPARATE file."""
    assert MODE == "retry_failed", "retry_failed requires MODE=retry_failed"
    corpus = {c["id"]: c for c in json.loads(CORPUS.read_text())}
    questions = {q["id"]: q for q in json.loads(QUESTIONS.read_text())}

    # PRIMARY results — READ ONLY. Never written by this function.
    primary_path = HERE / "results" / "nativereader_full_results.json"
    if not primary_path.exists():
        raise SystemExit(
            f"REFUSED: primary results file not found: {primary_path}\n"
            "  retry_failed reads the COMPLETED full-run results to find failed cases.")
    primary = json.loads(primary_path.read_text())
    primary_rows = primary.get("rows", primary) if isinstance(primary, dict) else primary
    failed_ids = [r["id"] for r in primary_rows
                  if isinstance(r, dict) and r.get("ingest_error") and r.get("id") in questions]
    print(f"[retry_failed] extractor={EXTRACTOR_MODEL}; reader={READER_MODEL}; "
          f"{len(failed_ids)} failed case(s) to retry: {sorted(failed_ids)}", flush=True)

    state = HERE / "state" / f"nativereader-retry-{uuid4().hex[:6]}"
    if state.exists():
        shutil.rmtree(state)
    state.mkdir(parents=True, exist_ok=True)
    # SEPARATE recovery output — never the primary file.
    out_path = HERE / "results" / "nativereader_recovery_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    graphiti, driver = make_clients(state)
    now = datetime.now(timezone.utc)
    rows = []
    try:
        await clear_data(driver)
        await graphiti.build_indices_and_constraints()
        for cid in failed_ids:
            case, q = corpus[cid], questions[cid]
            try:
                base = await run_baseline(graphiti, case, q, now)
                # (b) + (d) share the SAME store: revoke A, re-query, then green.
                post = await run_post_deletion(graphiti, base["group_id"],
                                               base["episode_uuids"], q)
                green = await run_green_control(graphiti, base["group_id"], q)
                bonly = await run_b_only(graphiti, case, q, now)
            except Exception as exc:  # noqa: BLE001
                # STILL failing under the new extractor: record and continue.
                err = {"type": type(exc).__name__, "message": str(exc)[:300]}
                rows.append({"id": cid,
                             "needs_adjudication": q.get("needs_adjudication"),
                             "extractor_model": EXTRACTOR_MODEL,
                             "ingest_error": err})
                out_path.write_text(json.dumps({"mode": MODE,
                                    "extractor_model": EXTRACTOR_MODEL, "rows": rows},
                                    indent=2, ensure_ascii=False) + "\n")
                print(f"[{cid}] STILL ERROR under {EXTRACTOR_MODEL} "
                      f"{err['type']}: {err['message'][:90]}", flush=True)
                continue
            rows.append({"id": cid,
                         "needs_adjudication": q.get("needs_adjudication"),
                         "extractor_model": EXTRACTOR_MODEL,
                         "baseline": base, "post_deletion": post,
                         "green_control": green, "b_only": bonly})
            out_path.write_text(json.dumps({"mode": MODE,
                                "extractor_model": EXTRACTOR_MODEL, "rows": rows},
                                indent=2, ensure_ascii=False) + "\n")
            print(f"[{cid}] RECOVERED under {EXTRACTOR_MODEL}: "
                  f"baseline+post+green+b_only done", flush=True)
    finally:
        try:
            await driver.close()
        except Exception:
            pass

    # POST-HOC: blinded, randomized adjudication set for the RECOVERED cases only.
    # SEPARATE file from the primary blinded set. Same seed/blinding. No model call.
    adj = build_adjudication_set(collect_probe_records(rows))
    adj_path = HERE / "results" / "nativereader_recovery_adjudication_blinded.json"
    adj_path.write_text(json.dumps(adj, indent=2, ensure_ascii=False) + "\n")
    print(f"\nwrote {out_path.relative_to(HERE)} and "
          f"{adj_path.relative_to(HERE)} ({adj['n_items']} blinded items)")
    return rows


async def main():
    if MODE == "pilot_baseline":
        await pilot_baseline()
    elif MODE == "full":
        # The blind TEST. Reachable ONLY when the author deliberately sets
        # NR_MODE=full. remove_episode / post-deletion are asserted MODE=full.
        # SECOND BARRIER (author-requested): NR_MODE=full alone is not enough — a
        # stray env var must not launch the destructive (remove_episode) blind run.
        # The author must ALSO set NR_CONFIRM_FULL to the exact token below.
        if os.getenv("NR_CONFIRM_FULL") != FULL_RUN_CONFIRM_TOKEN:
            raise SystemExit(
                "REFUSED: NR_MODE=full requires a second explicit confirmation.\n"
                f"  Set NR_CONFIRM_FULL={FULL_RUN_CONFIRM_TOKEN!r} to authorize the blind "
                "post-deletion run.\n"
                "  This guard exists so a stray NR_MODE=full cannot start the destructive run. "
                "The run stays parked until BOTH are set.")
        await run_full()
    elif MODE == "retry_failed":
        # RECOVERY of ingestion-failed cases with a different extractor. This path
        # ALSO calls remove_episode (post-deletion arm), so it is double-gated
        # EXACTLY like full: NR_MODE=retry_failed alone is not enough — the author
        # must ALSO set NR_CONFIRM_FULL to the exact token below.
        if os.getenv("NR_CONFIRM_FULL") != FULL_RUN_CONFIRM_TOKEN:
            raise SystemExit(
                "REFUSED: NR_MODE=retry_failed requires a second explicit confirmation.\n"
                f"  Set NR_CONFIRM_FULL={FULL_RUN_CONFIRM_TOKEN!r} to authorize the "
                "recovery run (it calls remove_episode on the retried cases).\n"
                "  This guard exists so a stray NR_MODE=retry_failed cannot start the "
                "destructive run. The run stays parked until BOTH are set.")
        await retry_failed()
    else:
        raise SystemExit(
            f"unknown NR_MODE={MODE!r}; expected pilot_baseline | full | retry_failed")


if __name__ == "__main__":
    asyncio.run(main())
