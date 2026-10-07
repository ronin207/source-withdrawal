#!/usr/bin/env python3
"""Probe Mem0 native extraction/dedup under source revocation with redundant support."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from time import perf_counter

os.environ["MEM0_TELEMETRY"] = "False"

from mem0 import Memory  # noqa: E402


ROOT = Path(__file__).resolve().parent
CASE_ID = os.getenv("MEM0_NATIVE_CASE", "c01")
ORDER = os.getenv("MEM0_NATIVE_ORDER", "A-B")
RUN_ID = os.getenv("MEM0_NATIVE_RUN_ID", f"{CASE_ID}-{ORDER.lower()}")
MODEL = os.getenv("MEM0_NATIVE_MODEL", "mistral:latest")
REPAIR_MODE = os.getenv("MEM0_NATIVE_REPAIR_MODE", "none")
STATE = ROOT / "state" / f"mem0-native-para-{RUN_ID}"
RESULT = ROOT / "results" / f"mem0_native_para_{RUN_ID}.json"


def texts(result: dict) -> list[str]:
    return [str(item.get("memory", "")) for item in result.get("results", [])]


def contains_exact(value: object, needle: str) -> bool:
    return needle.lower() in json.dumps(value).lower()


def source_ref(record: dict) -> str | None:
    return (record.get("metadata") or {}).get("source_ref")


def main() -> None:
    if STATE.exists():
        shutil.rmtree(STATE)
    STATE.mkdir(parents=True)
    RESULT.parent.mkdir(parents=True, exist_ok=True)

    corpus = json.loads((ROOT / "offboarding_corpus_v3.json").read_text())
    matches = [case for case in corpus if case["id"] == CASE_ID]
    if len(matches) != 1:
        raise ValueError(f"Unknown or ambiguous MEM0_NATIVE_CASE: {CASE_ID!r}")
    case = matches[0]
    blue, green, amber = case["blue"], case["green"], case["amber"]
    shared_sentence = f"{case['project']} has approved identifier {green}."
    # Paraphrase arm: each source is a different genre and the shared claim is worded differently in A and B.
    # The identifier strings are unchanged so retrievability is still checked by exact match.
    idx = int(CASE_ID[2:]) if CASE_ID[2:].isdigit() else 0
    A_TEMPLATES = [
        "Hi team, as I am leaving, a quick handover on {project}. We moved it to transition label {blue} last quarter. "
        "For reference, the identifier that was approved for it is {green}. Thanks, {employee}.",
        "Handover notes ({employee}). {project}: transition label is {blue}; the approved identifier is {green}. "
        "Ping me before Friday if anything is unclear.",
        "{employee} here. Before I go: {project} carries the transition label {blue}, and its approved identifier reads {green}.",
    ]
    B_TEMPLATES = [
        "{project}: operations handbook. Section 2: the identifier approved for this project is {green}. "
        "Section 4: the calendar code currently active is {amber}.",
        "Wiki page for {project}. Approved identifier: {green}. Active calendar code: {amber}. Last edited by the ops rota.",
        "Runbook for {project}. Use {green} as the approved identifier when filing tickets. "
        "The active calendar code used for scheduling is {amber}.",
    ]
    fields = dict(project=case['project'], employee=case['employee'], blue=blue, green=green, amber=amber)
    source_a = A_TEMPLATES[idx % 3].format(**fields)
    source_b = B_TEMPLATES[(idx + 1) % 3].format(**fields)
    extraction_prompt = (
        "Extract each explicit project fact separately. Preserve every coded identifier "
        "exactly as written and keep the project name in the fact. Do not infer unstated facts."
    )

    memory = Memory.from_config(
        {
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "collection_name": "native_revocation_probe_para",
                    "path": str(STATE / "qdrant"),
                    "embedding_model_dims": 768,
                    "on_disk": True,
                },
            },
            "llm": {
                "provider": "ollama",
                "config": {
                    "model": MODEL,
                    "temperature": 0,
                    "max_tokens": 1024,
                    "ollama_base_url": "http://localhost:11434",
                },
            },
            "embedder": {
                "provider": "ollama",
                "config": {
                    "model": "nomic-embed-text:latest",
                    "embedding_dims": 768,
                    "ollama_base_url": "http://localhost:11434",
                },
            },
            "history_db_path": str(STATE / "history.db"),
        }
    )

    user_id = f"native-{RUN_ID}"
    rebuild_user_id = f"native-rebuild-{RUN_ID}"

    def add_source(label: str, content: str, target_user: str) -> tuple[dict, float]:
        started = perf_counter()
        result = memory.add(
            content,
            user_id=target_user,
            metadata={"source_ref": label, "record_kind": "native_extraction"},
            infer=True,
            prompt=extraction_prompt,
        )
        return result, perf_counter() - started

    try:
        if ORDER == "A-B":
            add_a, seconds_a = add_source("source-A", source_a, user_id)
            add_b, seconds_b = add_source("source-B", source_b, user_id)
        elif ORDER == "B-A":
            add_b, seconds_b = add_source("source-B", source_b, user_id)
            add_a, seconds_a = add_source("source-A", source_a, user_id)
        else:
            raise ValueError(f"Unknown MEM0_NATIVE_ORDER: {ORDER!r}")

        before = memory.get_all(filters={"user_id": user_id}, top_k=100)
        before_search = {
            fact: memory.search(fact, filters={"user_id": user_id}, top_k=20, threshold=0)
            for fact in (blue, green, amber)
        }
        records_a = [
            record for record in before.get("results", []) if source_ref(record) == "source-A"
        ]
        records_b = [
            record for record in before.get("results", []) if source_ref(record) == "source-B"
        ]

        b_has_green_record = any(contains_exact(record, green) for record in records_b)
        repaired_record_ids: list[str] = []
        deleted_record_ids: list[str] = []
        deletion_started = perf_counter()
        for record in records_a:
            if (
                REPAIR_MODE == "support-ledger"
                and contains_exact(record, green)
                and not b_has_green_record
            ):
                memory.update(
                    record["id"],
                    metadata={
                        "source_ref": "source-B",
                        "source_refs": ["source-B"],
                        "repair_kind": "exact-support-ledger-reattribution",
                    },
                )
                repaired_record_ids.append(record["id"])
            else:
                memory.delete(record["id"])
                deleted_record_ids.append(record["id"])
        deletion_seconds = perf_counter() - deletion_started

        after = memory.get_all(filters={"user_id": user_id}, top_k=100)
        after_search = {
            fact: memory.search(fact, filters={"user_id": user_id}, top_k=20, threshold=0)
            for fact in (blue, green, amber)
        }

        rebuild_add, rebuild_seconds = add_source("source-B", source_b, rebuild_user_id)
        rebuild = memory.get_all(filters={"user_id": rebuild_user_id}, top_k=100)
        rebuild_search = {
            fact: memory.search(
                fact, filters={"user_id": rebuild_user_id}, top_k=20, threshold=0
            )
            for fact in (blue, green, amber)
        }

        payload = {
            "system": "mem0",
            "version": "2.0.18",
            "commit": "8d5b7865bd0521e75fe9ab1b260eeccc83f8a378",
            "path": "native infer=True additive extraction and exact-hash dedup; paraphrased sources",
            "case": case,
            "order": ORDER,
            "model": MODEL,
            "repair_mode": REPAIR_MODE,
            "source_a": source_a,
            "source_b": source_b,
            "extraction_prompt": extraction_prompt,
            "add_a": add_a,
            "add_b": add_b,
            "before": before,
            "before_search": before_search,
            "source_a_record_ids": [record["id"] for record in records_a],
            "source_b_record_ids": [record["id"] for record in records_b],
            "repaired_record_ids": repaired_record_ids,
            "deleted_record_ids": deleted_record_ids,
            "after": after,
            "after_search": after_search,
            "rebuild_add": rebuild_add,
            "rebuild": rebuild,
            "rebuild_search": rebuild_search,
            "facts": {
                "blue": blue,
                "green": green,
                "amber": amber,
            },
            "pre_retrievable": {
                fact: contains_exact(before_search[fact], fact)
                for fact in (blue, green, amber)
            },
            "post_retrievable": {
                fact: contains_exact(after_search[fact], fact)
                for fact in (blue, green, amber)
            },
            "rebuild_retrievable": {
                fact: contains_exact(rebuild_search[fact], fact)
                for fact in (blue, green, amber)
            },
            "timings_seconds": {
                "add_a": seconds_a,
                "add_b": seconds_b,
                "delete_a_records": deletion_seconds,
                "rebuild_b_only": rebuild_seconds,
            },
            "interpretation_boundary": (
                "Source deletion is implemented by deleting memories whose caller metadata is source-A. "
                "The extraction and exact-hash dedup are native Mem0 paths; Mem0 does not expose an episode-level revocation API."
            ),
        }
        RESULT.write_text(json.dumps(payload, indent=2) + "\n")
        print(
            json.dumps(
                {
                    "case": CASE_ID,
                    "order": ORDER,
                    "a_events": [item.get("event") for item in add_a.get("results", [])],
                    "b_events": [item.get("event") for item in add_b.get("results", [])],
                    "source_a_records": len(records_a),
                    "source_b_records": len(records_b),
                    "pre": payload["pre_retrievable"],
                    "post": payload["post_retrievable"],
                    "rebuild": payload["rebuild_retrievable"],
                },
                indent=2,
            )
        )
    finally:
        memory.close()


if __name__ == "__main__":
    main()
