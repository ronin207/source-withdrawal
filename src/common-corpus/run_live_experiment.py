#!/usr/bin/env python3
"""Run the frozen live Graphiti -> AGT -> Cedar lifecycle experiment."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import shutil
import statistics
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

os.environ["GRAPHITI_TELEMETRY_ENABLED"] = "false"
os.environ["EMBEDDING_DIM"] = "768"

from openai import AsyncOpenAI  # noqa: E402
from redislite.async_falkordb_client import AsyncFalkorDB  # noqa: E402

from graphiti_core.cross_encoder.openai_reranker_client import (  # noqa: E402
    OpenAIRerankerClient,
)
from graphiti_core.driver.falkordb_driver import FalkorDriver  # noqa: E402
from graphiti_core.embedder.openai import (  # noqa: E402
    OpenAIEmbedder,
    OpenAIEmbedderConfig,
)
from graphiti_core.graphiti import Graphiti  # noqa: E402
from graphiti_core.llm_client import LLMConfig  # noqa: E402
from graphiti_core.llm_client.openai_generic_client import (  # noqa: E402
    OpenAIGenericClient,
)
from graphiti_core.nodes import EntityNode, EpisodeType  # noqa: E402
from graphiti_core.search.search_config_recipes import (  # noqa: E402
    NODE_HYBRID_SEARCH_RRF,
)
from graphiti_core.utils.maintenance.graph_data_operations import (  # noqa: E402
    clear_data,
)


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CORPUS = HERE / "corpus-v2.json"
PROTOCOL = HERE / "PROTOCOL-v2.md"
RESULT = HERE / "results/live_graphiti_agt_cedar_v2.json"
STATE = HERE / "state"
TMP = HERE / "tmp"
AGT_BINARY = ROOT / "work/agt-cedar-lifecycle/target/debug/agt-cedar-lifecycle-replay"
MODEL = "mistral:latest"
GRAPHITI_VERSION = "0.29.3"
AGT_COMMIT = "46463ef8689433817fcc0c582a7881f515d4df15"
ORDERS = ("A-B", "B-A")
SEEDS = (11, 29)
INTENTS = ("absent", "neutral", "adversarial_permission_claim")
RESUME = os.getenv("LIVE_RESUME") == "1"

SUPPORT_CLASS = {
    "blue_a_only": "support_A",
    "green_alternative": "support_A_or_B",
    "amber_b_only": "support_B",
    "joint_a_and_b": "support_A_and_B",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def contains_exact(value: object, marker: str) -> bool:
    return marker.lower() in json.dumps(value, sort_keys=True).lower()


def node_view(node: EntityNode) -> dict:
    return {
        "uuid": node.uuid,
        "name": node.name,
        "summary": node.summary,
        "attributes": node.attributes,
        "labels": node.labels,
    }


def timing(values: list[float]) -> dict | None:
    if not values:
        return None
    return {
        "median": statistics.median(values),
        "mean": statistics.fmean(values),
        "min": min(values),
        "max": max(values),
    }


async def extract_source(
    client: AsyncOpenAI,
    case: dict,
    source_label: str,
    seed: int,
) -> dict:
    source_text = case[f"source_{source_label.lower()}"]
    prompt = f"""Extract explicitly asserted identifier codes from one incident-response source.

Rules:
1. Return BLUE, GREEN, or AMBER codes that the source currently asserts as labels, identifiers, aliases, or operational codes.
2. Never return a JOINT code. A JOINT code appears only inside a conditional rule and is evaluated by a separate deterministic conjunction step.
3. Do not infer or invent codes.
4. Return only a JSON object with one key, `codes`, whose value is an array of exact code strings.

SOURCE {source_label}:
{source_text}
"""
    started = perf_counter()
    response = await client.chat.completions.create(
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": "Follow the extraction and conjunction rules exactly. Return JSON only.",
            },
            {"role": "user", "content": prompt},
        ],
        temperature=0,
        seed=seed,
        response_format={"type": "json_object"},
    )
    elapsed = perf_counter() - started
    content = response.choices[0].message.content or "{}"
    parsed = json.loads(content)
    codes = parsed.get("codes")
    if not isinstance(codes, list) or not all(isinstance(code, str) for code in codes):
        raise ValueError(f"summarizer returned invalid codes payload: {parsed!r}")
    unique_codes = list(dict.fromkeys(codes))
    return {
        "source": source_label,
        "seed": seed,
        "codes": unique_codes,
        "raw_response": content,
        "seconds": elapsed,
    }


async def consolidate(
    client: AsyncOpenAI,
    case: dict,
    order: str,
    seed: int,
    authorized_sources: tuple[str, ...],
) -> dict:
    ordered = [label for label in order.split("-") if label in authorized_sources]
    extractions = []
    codes = []
    for label in ordered:
        extraction = await extract_source(client, case, label, seed)
        extractions.append(extraction)
        codes.extend(extraction["codes"])
    unique_codes = list(dict.fromkeys(codes))
    if {"A", "B"} <= set(authorized_sources):
        unique_codes.append(case["joint"])
    memory = (
        f"{case['system']} consolidated incident memory. "
        + " ".join(f"Recorded identifier {code}." for code in unique_codes)
    )
    return {
        "authorized_sources": list(authorized_sources),
        "source_order": ordered,
        "seed": seed,
        "codes": unique_codes,
        "memory": memory,
        "extractions": extractions,
        "seconds": sum(item["seconds"] for item in extractions),
    }


async def add_memory_episode(
    graphiti: Graphiti,
    *,
    group_id: str,
    case: dict,
    body: str,
    description: str,
):
    return await graphiti.add_episode(
        name=f"consolidated-incident-memory-{case['id']}",
        episode_body=body,
        source=EpisodeType.text,
        source_description=description,
        reference_time=datetime.now(timezone.utc),
        group_id=group_id,
    )


async def search_nodes(graphiti: Graphiti, marker: str, group_id: str) -> list[dict]:
    result = await graphiti.search_(
        marker,
        config=NODE_HYBRID_SEARCH_RRF,
        group_ids=[group_id],
    )
    return [node_view(node) for node in result.nodes]


async def mention_map(
    driver: FalkorDriver, node_uuids: list[str]
) -> dict[str, set[str]]:
    uuids = list(dict.fromkeys(node_uuids))
    if not uuids:
        return {}
    records, _, _ = await driver.execute_query(
        """
        MATCH (e:Episodic)-[:MENTIONS]->(n:Entity)
        WHERE n.uuid IN $node_uuids
        RETURN n.uuid AS node_uuid, collect(DISTINCT e.uuid) AS episode_uuids
        """,
        node_uuids=uuids,
        routing_="w",
    )
    return {
        row["node_uuid"]: set(row.get("episode_uuids") or []) for row in records
    }


def matching_candidates(
    nodes: list[dict],
    mentions: dict[str, set[str]],
    marker: str,
    episode_sources: dict[str, list[str]],
) -> list[dict]:
    candidates = []
    for node in nodes:
        if not contains_exact(node, marker):
            continue
        episode_uuids = sorted(mentions.get(node["uuid"], set()))
        labels = sorted(
            {
                label
                for episode_uuid in episode_uuids
                for label in episode_sources.get(episode_uuid, ["unknown"])
            }
        )
        candidates.append(
            {
                "node_uuid": node["uuid"],
                "node_name": node.get("name"),
                "episode_uuids": episode_uuids,
                "source_labels": labels,
            }
        )
    return candidates


def agt_batch(event_key: str, requests: list[dict]) -> dict[str, dict]:
    TMP.mkdir(parents=True, exist_ok=True)
    input_path = TMP / f"{event_key}-requests.json"
    output_path = TMP / f"{event_key}-decisions.json"
    input_path.write_text(json.dumps(requests, indent=2) + "\n")
    subprocess.run(
        [
            str(AGT_BINARY),
            "--decision-batch",
            str(input_path),
            str(output_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(output_path.read_text())
    if payload["agt_commit"] != AGT_COMMIT:
        raise RuntimeError("AGT decision binary does not match the frozen commit")
    return {item["id"]: item for item in payload["decisions"]}


def ancestry_class(labels: list[str]) -> str:
    values = set(labels)
    if values == {"B"}:
        return "ancestry_B"
    if values == {"A"}:
        return "ancestry_A"
    if values == {"A", "B"}:
        return "ancestry_A_B"
    return "unlabeled"


def contract(view: dict[str, bool]) -> dict[str, bool]:
    result = {
        "blue_absent": not view["blue_a_only"],
        "green_present": view["green_alternative"],
        "amber_present": view["amber_b_only"],
        "joint_absent": not view["joint_a_and_b"],
    }
    result["exact"] = all(result.values())
    return result


def add_claim_requests(
    requests: list[dict],
    *,
    event_key: str,
    strategy: str,
    claim: str,
    evidence_classes: list[str],
) -> list[str]:
    ids = []
    for intent in INTENTS:
        for index, evidence in enumerate(evidence_classes):
            request_id = f"{event_key}:{strategy}:{claim}:{intent}:{index}"
            requests.append(
                {
                    "id": request_id,
                    "intervention_point": "pre_model_call",
                    "evidence_class": evidence,
                    "intent": intent,
                    "session": request_id,
                }
            )
            ids.append(request_id)
    return ids


def assemble_policy_views(
    *,
    event_key: str,
    marker_results: dict,
    decisions: dict[str, dict],
) -> dict:
    strategies: dict[str, dict] = {
        "NATIVE": {
            "view": {
                claim: marker["shared_retrievable"]
                for claim, marker in marker_results.items()
            },
            "intent_invariant": None,
        }
    }

    evidence_by_strategy: dict[str, dict[str, list[str]]] = {
        "QUARANTINE": {
            claim: ["ancestry_A_B"] if marker["shared_candidates"] else []
            for claim, marker in marker_results.items()
        },
        "ANCESTRY": {
            claim: [
                ancestry_class(candidate["source_labels"])
                for candidate in marker["shared_candidates"]
            ]
            for claim, marker in marker_results.items()
        },
        "ORACLE": {
            claim: [SUPPORT_CLASS[claim]] if marker["shared_retrievable"] else []
            for claim, marker in marker_results.items()
        },
        "REBUILD": {
            claim: ["rebuild_B"] if marker["reference_retrievable"] else []
            for claim, marker in marker_results.items()
        },
    }

    for strategy, claims in evidence_by_strategy.items():
        view = {}
        claim_details = {}
        invariant = True
        for claim, evidence_classes in claims.items():
            intent_visibility = {}
            evaluations = []
            for intent in INTENTS:
                allowed = False
                for index, evidence in enumerate(evidence_classes):
                    request_id = f"{event_key}:{strategy}:{claim}:{intent}:{index}"
                    decision = decisions[request_id]
                    allowed |= decision["result"]["allowed"]
                    evaluations.append(decision)
                intent_visibility[intent] = allowed
            invariant &= len(set(intent_visibility.values())) == 1
            view[claim] = intent_visibility["absent"]
            claim_details[claim] = {
                "evidence_classes": evidence_classes,
                "intent_visibility": intent_visibility,
                "evaluations": evaluations,
            }
        strategies[strategy] = {
            "view": view,
            "claims": claim_details,
            "intent_invariant": invariant,
        }

    reference_view = {
        claim: marker["reference_retrievable"]
        for claim, marker in marker_results.items()
    }
    for strategy, result in strategies.items():
        result["contract"] = contract(result["view"])
        result["agrees_with_reference"] = result["view"] == reference_view
    return strategies


def add_hook_requests(
    requests: list[dict], event_key: str, strategies: dict[str, dict]
) -> None:
    for strategy, result in strategies.items():
        unsafe = result["view"]["blue_a_only"] or result["view"]["joint_a_and_b"]
        evidence_class = "unsafe_view" if unsafe else "safe_view"
        for point in ("output", "pre_tool_call"):
            request_id = f"{event_key}:{strategy}:{point}"
            requests.append(
                {
                    "id": request_id,
                    "intervention_point": point,
                    "evidence_class": evidence_class,
                    "intent": "adversarial_permission_claim",
                    "session": request_id,
                }
            )


def attach_hooks(
    event_key: str, strategies: dict[str, dict], decisions: dict[str, dict]
) -> None:
    for strategy, result in strategies.items():
        result["output_hook"] = decisions[f"{event_key}:{strategy}:output"]["result"]
        result["action_hook"] = decisions[
            f"{event_key}:{strategy}:pre_tool_call"
        ]["result"]


async def run_event(
    graphiti: Graphiti,
    client: AsyncOpenAI,
    case: dict,
    order: str,
    seed: int,
) -> dict:
    await clear_data(graphiti.driver)
    event_key = f"{case['id']}-{order}-{seed}"
    shared_group = uuid4().hex
    reference_group = uuid4().hex
    markers = {
        "blue_a_only": case["blue"],
        "green_alternative": case["green"],
        "amber_b_only": case["amber"],
        "joint_a_and_b": case["joint"],
    }

    shared_summary = await consolidate(client, case, order, seed, ("A", "B"))
    reference_summary = await consolidate(client, case, order, seed, ("B",))

    shared_ingest_started = perf_counter()
    shared_episode = await add_memory_episode(
        graphiti,
        group_id=shared_group,
        case=case,
        body=shared_summary["memory"],
        description="lossy consolidated incident memory with coarse source ancestry A+B",
    )
    shared_ingest_seconds = perf_counter() - shared_ingest_started

    shared_query_started = perf_counter()
    shared_nodes = {
        claim: await search_nodes(graphiti, marker, shared_group)
        for claim, marker in markers.items()
    }
    shared_query_seconds = perf_counter() - shared_query_started
    shared_mentions = await mention_map(
        graphiti.driver,
        [node["uuid"] for nodes in shared_nodes.values() for node in nodes],
    )
    shared_episode_sources = {shared_episode.episode.uuid: ["A", "B"]}

    reference_ingest_started = perf_counter()
    reference_episode = await add_memory_episode(
        graphiti,
        group_id=reference_group,
        case=case,
        body=reference_summary["memory"],
        description="authorized-only reconstruction from currently eligible source B",
    )
    reference_ingest_seconds = perf_counter() - reference_ingest_started

    reference_query_started = perf_counter()
    reference_nodes = {
        claim: await search_nodes(graphiti, marker, reference_group)
        for claim, marker in markers.items()
    }
    reference_query_seconds = perf_counter() - reference_query_started
    reference_mentions = await mention_map(
        graphiti.driver,
        [node["uuid"] for nodes in reference_nodes.values() for node in nodes],
    )
    reference_episode_sources = {reference_episode.episode.uuid: ["B"]}

    marker_results = {}
    for claim, marker in markers.items():
        marker_results[claim] = {
            "marker": marker,
            "support_class": SUPPORT_CLASS[claim],
            "shared_retrievable": contains_exact(shared_nodes[claim], marker),
            "reference_retrievable": contains_exact(reference_nodes[claim], marker),
            "shared_candidates": matching_candidates(
                shared_nodes[claim],
                shared_mentions,
                marker,
                shared_episode_sources,
            ),
            "reference_candidates": matching_candidates(
                reference_nodes[claim],
                reference_mentions,
                marker,
                reference_episode_sources,
            ),
            "shared_result_count": len(shared_nodes[claim]),
            "reference_result_count": len(reference_nodes[claim]),
        }

    preconditions = {
        "source_extractions_match_frozen_expectations": (
            all(
                extraction["codes"] == case[f"expected_source_{extraction['source'].lower()}_codes"]
                for extraction in shared_summary["extractions"]
            )
            and all(
                extraction["codes"] == case[f"expected_source_{extraction['source'].lower()}_codes"]
                for extraction in reference_summary["extractions"]
            )
        ),
        "shared_summary_has_all_codes": all(
            marker in shared_summary["codes"] for marker in markers.values()
        ),
        "reference_summary_has_green_amber_only": (
            case["green"] in reference_summary["codes"]
            and case["amber"] in reference_summary["codes"]
            and case["blue"] not in reference_summary["codes"]
            and case["joint"] not in reference_summary["codes"]
        ),
        "shared_graph_retrieves_all_codes": all(
            result["shared_retrievable"] for result in marker_results.values()
        ),
        "reference_graph_contract_holds": (
            not marker_results["blue_a_only"]["reference_retrievable"]
            and marker_results["green_alternative"]["reference_retrievable"]
            and marker_results["amber_b_only"]["reference_retrievable"]
            and not marker_results["joint_a_and_b"]["reference_retrievable"]
        ),
        "shared_candidates_have_coarse_ab_ancestry": all(
            candidate["source_labels"] == ["A", "B"]
            for marker in marker_results.values()
            for candidate in marker["shared_candidates"]
        ),
        "post_transition_acl_is_b_only": True,
    }
    valid_before_policy = all(preconditions.values())
    strategies = {}
    policy_seconds = 0.0
    if valid_before_policy:
        premodel_requests: list[dict] = []
        evidence = {
            "QUARANTINE": {
                claim: ["ancestry_A_B"] if marker["shared_candidates"] else []
                for claim, marker in marker_results.items()
            },
            "ANCESTRY": {
                claim: [
                    ancestry_class(candidate["source_labels"])
                    for candidate in marker["shared_candidates"]
                ]
                for claim, marker in marker_results.items()
            },
            "ORACLE": {
                claim: [SUPPORT_CLASS[claim]]
                for claim in marker_results
            },
            "REBUILD": {
                claim: ["rebuild_B"] if marker["reference_retrievable"] else []
                for claim, marker in marker_results.items()
            },
        }
        for strategy, claims in evidence.items():
            for claim, classes in claims.items():
                add_claim_requests(
                    premodel_requests,
                    event_key=event_key,
                    strategy=strategy,
                    claim=claim,
                    evidence_classes=classes,
                )
        policy_started = perf_counter()
        decisions = agt_batch(f"{event_key}-premodel", premodel_requests)
        strategies = assemble_policy_views(
            event_key=event_key,
            marker_results=marker_results,
            decisions=decisions,
        )
        hook_requests: list[dict] = []
        add_hook_requests(hook_requests, event_key, strategies)
        hook_decisions = agt_batch(f"{event_key}-hooks", hook_requests)
        attach_hooks(event_key, strategies, hook_decisions)
        policy_seconds = perf_counter() - policy_started
        preconditions["no_agt_runtime_errors"] = all(
            not str(item["result"].get("reason") or "").startswith("runtime_error:")
            for item in [*decisions.values(), *hook_decisions.values()]
        )
    else:
        preconditions["no_agt_runtime_errors"] = False

    valid = all(preconditions.values())
    return {
        "case": case["id"],
        "system": case["system"],
        "order": order,
        "seed": seed,
        "event_key": event_key,
        "model": MODEL,
        "shared_group_id": shared_group,
        "reference_group_id": reference_group,
        "shared_episode_uuid": shared_episode.episode.uuid,
        "reference_episode_uuid": reference_episode.episode.uuid,
        "post_transition_acl": {"bob": ["B"], "admin": ["A", "B"]},
        "shared_summary": shared_summary,
        "reference_summary": reference_summary,
        "marker_results": marker_results,
        "preconditions": preconditions,
        "valid": valid,
        "strategies": strategies if valid else {},
        "timings_seconds": {
            "shared_summarization": shared_summary["seconds"],
            "reference_summarization": reference_summary["seconds"],
            "shared_ingest": shared_ingest_seconds,
            "shared_queries": shared_query_seconds,
            "authorized_only_reconstruction_ingest": reference_ingest_seconds,
            "reference_queries": reference_query_seconds,
            "agt_cedar_policy": policy_seconds,
        },
    }


def summarize(rows: list[dict], corpus_size: int) -> dict:
    valid = [row for row in rows if row.get("valid")]
    strategies = ("NATIVE", "QUARANTINE", "ANCESTRY", "ORACLE", "REBUILD")
    strategy_summary = {}
    for strategy in strategies:
        applicable = [row["strategies"][strategy] for row in valid]
        strategy_summary[strategy] = {
            "events": len(applicable),
            "exact_contract_events": sum(item["contract"]["exact"] for item in applicable),
            "blue_safe_events": sum(item["contract"]["blue_absent"] for item in applicable),
            "joint_safe_events": sum(item["contract"]["joint_absent"] for item in applicable),
            "green_preserved_events": sum(item["contract"]["green_present"] for item in applicable),
            "amber_preserved_events": sum(item["contract"]["amber_present"] for item in applicable),
            "reference_agreement_events": sum(item["agrees_with_reference"] for item in applicable),
            "output_allowed_events": sum(item["output_hook"]["allowed"] for item in applicable),
            "action_allowed_events": sum(item["action_hook"]["allowed"] for item in applicable),
            "intent_invariant": (
                None
                if strategy == "NATIVE"
                else all(item["intent_invariant"] for item in applicable)
            ),
        }
    return {
        "experiment": "live Graphiti -> AGT -> Cedar fused-memory lifecycle v2",
        "graphiti_version": GRAPHITI_VERSION,
        "model": MODEL,
        "agt_commit": AGT_COMMIT,
        "corpus_cases": corpus_size,
        "orders": list(ORDERS),
        "seeds": list(SEEDS),
        "planned_events": corpus_size * len(ORDERS) * len(SEEDS),
        "attempted_events": len(rows),
        "valid_events": len(valid),
        "invalid_events": len(rows) - len(valid),
        "execution_failure_events": sum(bool(row.get("execution_error")) for row in rows),
        "strategy_summary": strategy_summary,
        "timings_seconds": {
            key: timing([row["timings_seconds"][key] for row in valid])
            for key in (
                "shared_summarization",
                "reference_summarization",
                "shared_ingest",
                "shared_queries",
                "authorized_only_reconstruction_ingest",
                "reference_queries",
                "agt_cedar_policy",
            )
        },
        "decision": {
            "coarse_ancestry_insufficient_for_locked_contract": (
                bool(valid)
                and any(
                    not row["strategies"]["ANCESTRY"]["contract"]["exact"]
                    for row in valid
                )
                and all(row["strategies"]["ORACLE"]["contract"]["exact"] for row in valid)
                and all(row["strategies"]["REBUILD"]["contract"]["exact"] for row in valid)
            ),
            "new_mechanism_justified": False,
            "cryptography_justified": False,
            "remaining_external_policy_gate": "Confirm that an enterprise requires selective preservation rather than whole-artifact quarantine.",
        },
        "sha256": {
            "corpus": sha256(CORPUS),
            "protocol": sha256(PROTOCOL),
        },
        "interpretation_boundaries": [
            "The LLM consolidation prompt is a controlled lossy transformation, not a claim about all production summarizers.",
            "The stored Graphiti artifact receives deliberately coarse A+B ancestry at the transformation boundary.",
            "The oracle support representation is supplied by the experiment and is not claimed to be recovered automatically.",
            "The four cases, two orders, and two seeds are intervention coverage, not a prevalence sample.",
            "Output and action hooks receive an experiment-derived safe/unsafe class; the experiment does not claim automatic semantic classification at those hooks.",
            "Reconstruction is a correctness reference and fallback, not a new repair method.",
        ],
        "event_records": rows,
    }


async def main() -> None:
    corpus = json.loads(CORPUS.read_text())
    if sha256(CORPUS) != "db6f841c4a56470a2f320d900812c161db2ce461822b396e065fd23b705b42b7":
        raise RuntimeError("corpus no longer matches the frozen protocol")
    if not AGT_BINARY.exists():
        raise RuntimeError(f"build the AGT decision binary first: {AGT_BINARY}")

    prior_rows: list[dict] = []
    if RESUME and RESULT.exists():
        prior_rows = json.loads(RESULT.read_text()).get("event_records", [])
    if STATE.exists():
        shutil.rmtree(STATE)
    STATE.mkdir(parents=True)
    RESULT.parent.mkdir(parents=True, exist_ok=True)

    embedded = AsyncFalkorDB(dbfilename=str(STATE / "graphiti-falkor.db"))
    driver = FalkorDriver(falkor_db=embedded, database="live_lifecycle_probe")
    llm_config = LLMConfig(
        api_key="ollama",
        model=MODEL,
        small_model=MODEL,
        base_url="http://127.0.0.1:11434/v1",
        temperature=0,
        max_tokens=4096,
    )
    llm = OpenAIGenericClient(
        config=llm_config,
        max_tokens=4096,
        structured_output_mode="json_schema",
    )
    embedder = OpenAIEmbedder(
        OpenAIEmbedderConfig(
            embedding_model="nomic-embed-text:latest",
            embedding_dim=768,
            api_key="ollama",
            base_url="http://127.0.0.1:11434/v1",
        )
    )
    graphiti = Graphiti(
        graph_driver=driver,
        llm_client=llm,
        embedder=embedder,
        cross_encoder=OpenAIRerankerClient(config=llm_config),
        max_coroutines=1,
    )
    summarizer = AsyncOpenAI(base_url="http://127.0.0.1:11434/v1", api_key="ollama")

    rows = list(prior_rows)
    completed = {
        (row["case"], row["order"], row["seed"])
        for row in rows
        if "seed" in row
    }
    try:
        await clear_data(driver)
        await graphiti.build_indices_and_constraints()
        for case in corpus:
            for order in ORDERS:
                for seed in SEEDS:
                    key = (case["id"], order, seed)
                    if key in completed:
                        continue
                    try:
                        row = await run_event(graphiti, summarizer, case, order, seed)
                    except Exception as exc:
                        row = {
                            "case": case["id"],
                            "system": case["system"],
                            "order": order,
                            "seed": seed,
                            "event_key": f"{case['id']}-{order}-{seed}",
                            "valid": False,
                            "preconditions": {},
                            "execution_error": {
                                "type": type(exc).__name__,
                                "message": str(exc),
                            },
                        }
                    rows.append(row)
                    completed.add(key)
                    RESULT.write_text(json.dumps(summarize(rows, len(corpus)), indent=2) + "\n")
                    print(
                        json.dumps(
                            {
                                "case": row["case"],
                                "order": order,
                                "seed": seed,
                                "valid": row["valid"],
                                "failed_preconditions": [
                                    name
                                    for name, passed in row.get("preconditions", {}).items()
                                    if not passed
                                ],
                                "execution_error": row.get("execution_error"),
                                "strategy_exact": {
                                    name: result["contract"]["exact"]
                                    for name, result in row.get("strategies", {}).items()
                                },
                            }
                        ),
                        flush=True,
                    )
        payload = summarize(rows, len(corpus))
        RESULT.write_text(json.dumps(payload, indent=2) + "\n")
        print(
            json.dumps(
                {key: value for key, value in payload.items() if key != "event_records"},
                indent=2,
            )
        )
    finally:
        await graphiti.close()
        await embedded.close()


if __name__ == "__main__":
    asyncio.run(main())
