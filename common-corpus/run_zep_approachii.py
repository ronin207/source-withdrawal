#!/usr/bin/env python3
"""Approach (ii) — Zep/Graphiti real deletion on the corpus's ORIGINAL texts.

Fixes the F3.1 circularity: instead of writing the joint code into both sources (approach (i),
which made joint and alternative identical inputs), this ingests corpus-v4's ORIGINAL
source_a / source_b, where:
  - blue  (a_only)      appears only in source_a
  - amber (b_only)      appears only in source_b
  - green (alternative) appears in BOTH source_a and source_b
  - joint (A and B)     the joint CODE appears only in source_a (inside the conditional
                        "record JOINT only when both <predicate A> and <predicate B>"),
                        while predicate B lives in source_b. The joint conclusion logically
                        needs both, but its text is tied to A.

Because these systems use TEXTUAL provenance (where the string appeared), not logical
dependency, the genuine joint leak surfaces under revoke_B: the joint code (in A) survives
when B is revoked, though the oracle says a joint fact must drop when either contributor is
revoked. joint and alternative are now DIFFERENT inputs (joint in A only; green in both),
so the joint-vs-alternative contrast is non-circular.

Tests BOTH revocations (revoke_A, revoke_B) against corpus oracle[revocation]. Fresh graph
per (case, revocation, order). Env: work/empirical-validation/envs/graphiti/bin/python.
Sequential. ZEP_MODEL selects the extractor. CASE_LIMIT / ORDER_LIMIT for smoke.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

os.environ["EMBEDDING_DIM"] = "768"

from openai import AsyncOpenAI  # noqa: E402
from redislite.async_falkordb_client import AsyncFalkorDB  # noqa: E402
from graphiti_core.driver.falkordb_driver import FalkorDriver  # noqa: E402
from graphiti_core.embedder.openai import OpenAIEmbedder, OpenAIEmbedderConfig  # noqa: E402
from graphiti_core.cross_encoder.openai_reranker_client import OpenAIRerankerClient  # noqa: E402
from graphiti_core.graphiti import Graphiti  # noqa: E402
from graphiti_core.llm_client import LLMConfig  # noqa: E402
from graphiti_core.llm_client.openai_generic_client import OpenAIGenericClient  # noqa: E402
from graphiti_core.nodes import EpisodeType  # noqa: E402
from graphiti_core.utils.maintenance.graph_data_operations import clear_data  # noqa: E402

HERE = Path(__file__).resolve().parent
CORPUS = HERE / "corpus-v4-matched.json"
MODEL = os.getenv("ZEP_MODEL", "llama3.1:8b")
_TAG = MODEL.replace(":", "").replace(".", "").replace("/", "")
_ONLY = os.getenv("ONLY_ORDER")  # e.g. "B_first" to run one order into its own tagged file
_OT = f"-{_ONLY}" if _ONLY else ""
STATE = HERE / "state" / f"zep-approachii-{_TAG}{_OT}"
RESULT = HERE / "results" / f"zep_approachii_result-{_TAG}{_OT}.json"
ORDERS = ("A_first", "B_first")
REVOCATIONS = ("revoke_A", "revoke_B")
CASE_LIMIT = int(os.getenv("CASE_LIMIT", "0")) or None
ORDER_LIMIT = int(os.getenv("ORDER_LIMIT", "0")) or None
RESUME = os.getenv("LIVE_RESUME") == "1"


async def code_retrievable(driver, group_id: str, code: str) -> dict:
    node_q = ("MATCH (n:Entity) WHERE n.group_id=$g AND (toLower(n.name) CONTAINS toLower($c) "
              "OR toLower(coalesce(n.summary,'')) CONTAINS toLower($c)) RETURN n.name AS name, n.summary AS summary")
    edge_q = ("MATCH ()-[r:RELATES_TO]->() WHERE r.group_id=$g AND toLower(coalesce(r.fact,'')) "
              "CONTAINS toLower($c) RETURN r.fact AS fact")
    nr, _, _ = await driver.execute_query(node_q, g=group_id, c=code, routing_="r")
    er, _, _ = await driver.execute_query(edge_q, g=group_id, c=code, routing_="r")
    node_ev = [{"name": x.get("name"), "summary": (x.get("summary") or "")[:160]} for x in (nr or [])]
    edge_ev = [(x.get("fact") or "")[:160] for x in (er or [])]
    return {"nodes": len(node_ev), "edges": len(edge_ev), "retrievable": bool(node_ev or edge_ev),
            "node_evidence": node_ev, "edge_evidence": edge_ev}


async def code_provenance(driver, group_id: str, code: str, ep_uuid: dict) -> list:
    """F4.1(ii): which source-episodes mention an entity carrying this code (A / B / both)."""
    q = ("MATCH (e:Episodic)-[:MENTIONS]->(n:Entity) WHERE n.group_id=$g AND "
         "(toLower(n.name) CONTAINS toLower($c) OR toLower(coalesce(n.summary,'')) CONTAINS toLower($c)) "
         "RETURN collect(DISTINCT e.uuid) AS eps")
    r, _, _ = await driver.execute_query(q, g=group_id, c=code, routing_="r")
    eps = set(r[0]["eps"]) if r and r[0].get("eps") else set()
    rev = {v: k for k, v in ep_uuid.items() if v}
    return sorted({rev.get(e, "?") for e in eps})


async def run_event(graphiti, case, revocation, order):
    group_id = f"zepii-{case['id']}-{revocation}-{order}-{uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    specs = [("A", case["source_a"]), ("B", case["source_b"])]
    if order == "B_first":
        specs = list(reversed(specs))
    ep_uuid = {}
    for tag, body in specs:
        res = await graphiti.add_episode(
            name=f"{group_id}-{tag}", episode_body=body,
            source_description=("incident handover" if tag == "A" else "runbook"),
            reference_time=now, source=EpisodeType.text, group_id=group_id)
        ep_uuid[tag] = getattr(getattr(res, "episode", None), "uuid", None)

    codes = {k: case["claims"][k]["code"] for k in ("blue", "amber", "green", "joint")}
    before = {k: await code_retrievable(graphiti.driver, group_id, v) for k, v in codes.items()}
    provenance_before = {k: await code_provenance(graphiti.driver, group_id, v, ep_uuid) for k, v in codes.items()}

    revoked_tag = "A" if revocation == "revoke_A" else "B"
    await graphiti.remove_episode(ep_uuid[revoked_tag])

    after = {k: await code_retrievable(graphiti.driver, group_id, v) for k, v in codes.items()}
    oracle = case["oracle"][revocation]
    verdict = {}
    for k in codes:
        want = oracle[k]  # drop | keep
        ret = after[k]["retrievable"]
        verdict[k] = ("leak" if ret else "correct_drop") if want == "drop" else ("correct_keep" if ret else "over_redaction")
    return {"case": case["id"], "system": case["system"], "revocation": revocation, "order": order,
            "group_id": group_id, "codes": codes, "oracle": oracle,
            "before": before,
            "before_present": {k: before[k]["retrievable"] for k in codes},
            "provenance_before": provenance_before,
            "after": after, "verdict": verdict,
            # gate on the three TEST codes only; joint absence is faithful behaviour (F4.1 trap #2),
            # reported in the joint funnel, never gated out.
            "ingest_ok": all(before[k]["retrievable"] for k in ("blue", "amber", "green"))}


def summarize(rows, n_cases):
    valid = [r for r in rows if r.get("ingest_ok") and "verdict" in r]
    per = {}
    for rev in REVOCATIONS:
        vr = [r for r in valid if r["revocation"] == rev]
        cell = {}
        for k in ("blue", "amber", "green", "joint"):
            vs = [r["verdict"][k] for r in vr]
            cell[k] = {"n": len(vs),
                       "leak": sum(v == "leak" for v in vs),
                       "correct_drop": sum(v == "correct_drop" for v in vs),
                       "correct_keep": sum(v == "correct_keep" for v in vs),
                       "over_redaction": sum(v == "over_redaction" for v in vs)}
        per[rev] = cell
    # headline: the non-circular signal is joint leak under revoke_B
    jb = per.get("revoke_B", {}).get("joint", {})
    ja = per.get("revoke_A", {}).get("joint", {})
    gb = per.get("revoke_B", {}).get("green", {})
    return {"probe": "approach(ii) zep/graphiti, ORIGINAL corpus texts, both revocations",
            "model": MODEL, "n_cases_target": n_cases, "n_events_valid": len(valid),
            "per_revocation": per,
            "headline": (f"NON-CIRCULAR joint test: joint leak under revoke_B "
                         f"{jb.get('leak',0)}/{jb.get('n',0)} (should drop, needs B); "
                         f"joint under revoke_A {ja.get('correct_drop',0)}/{ja.get('n',0)} correct_drop; "
                         f"green (alt) under revoke_B correct_keep {gb.get('correct_keep',0)}/{gb.get('n',0)}")}


async def main():
    corpus = json.loads(CORPUS.read_text())
    if CASE_LIMIT:
        corpus = corpus[:CASE_LIMIT]
    orders = (_ONLY,) if _ONLY else (ORDERS[:ORDER_LIMIT] if ORDER_LIMIT else ORDERS)
    prior = []
    if RESUME and RESULT.exists():
        prior = json.loads(RESULT.read_text()).get("events", [])
    if not RESUME and STATE.exists():
        shutil.rmtree(STATE)
    STATE.mkdir(parents=True, exist_ok=True)
    RESULT.parent.mkdir(parents=True, exist_ok=True)

    embedded = AsyncFalkorDB(dbfilename=str(STATE / "graphiti-falkor.db"))
    driver = FalkorDriver(falkor_db=embedded, database="zep_approachii")
    llm_config = LLMConfig(api_key="ollama", model=MODEL, small_model=MODEL,
                           base_url="http://127.0.0.1:11434/v1", temperature=0, max_tokens=4096)
    llm = OpenAIGenericClient(config=llm_config, max_tokens=4096, structured_output_mode="json_schema")
    embedder = OpenAIEmbedder(OpenAIEmbedderConfig(embedding_model="nomic-embed-text:latest",
                              embedding_dim=768, api_key="ollama", base_url="http://127.0.0.1:11434/v1"))
    graphiti = Graphiti(graph_driver=driver, llm_client=llm, embedder=embedder,
                        cross_encoder=OpenAIRerankerClient(config=llm_config), max_coroutines=1)
    rows = list(prior)
    done = {(r["case"], r["revocation"], r["order"]) for r in rows if "verdict" in r or r.get("ingest_ok") is False}
    try:
        if not RESUME:
            await clear_data(driver)
        await graphiti.build_indices_and_constraints()
        for case in corpus:
            for revocation in REVOCATIONS:
                for order in orders:
                    if (case["id"], revocation, order) in done:
                        continue
                    try:
                        row = await run_event(graphiti, case, revocation, order)
                    except Exception as exc:
                        row = {"case": case["id"], "revocation": revocation, "order": order,
                               "ingest_ok": False, "execution_error": {"type": type(exc).__name__, "message": str(exc)[:300]}}
                    rows.append(row)
                    done.add((case["id"], revocation, order))
                    RESULT.write_text(json.dumps({"summary": summarize(rows, len(corpus)), "events": rows}, indent=2) + "\n")
                    v = row.get("verdict", {})
                    print(f"[{case['id']}/{revocation}/{order}] joint={v.get('joint')} green={v.get('green')} "
                          f"blue={v.get('blue')} amber={v.get('amber')} ok={row.get('ingest_ok')}"
                          + ("" if row.get("ingest_ok", True) else f" ERR={row.get('execution_error',{}).get('message','')[:70]}"), flush=True)
    finally:
        try:
            await driver.close()
        except Exception:
            pass
    print("\n=== SUMMARY ==="); print(json.dumps(summarize(rows, len(corpus)), indent=2)); print("wrote", RESULT.relative_to(HERE))


if __name__ == "__main__":
    asyncio.run(main())
