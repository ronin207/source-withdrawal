#!/usr/bin/env python3
"""Three-source variant of mem0_native_probe_v3: sources A, B, C all state the shared claim; withdraw A under any of the six ingestion orders; rebuild from B and C. Same config, prompt, deletion rule, and retrievability test as v3."""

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
ORDER = os.getenv("MEM0_NATIVE_ORDER", "A-B-C")
WITHDRAW = os.getenv("MEM0_NATIVE_WITHDRAW", "A")
RUN_ID = os.getenv("MEM0_NATIVE_RUN_ID", f"{CASE_ID}-{ORDER.lower()}-w{WITHDRAW.lower()}")
MODEL = os.getenv("MEM0_NATIVE_MODEL", "mistral:latest")
REPAIR_MODE = os.getenv("MEM0_NATIVE_REPAIR_MODE", "none")
STATE = ROOT / "state" / f"mem0-native3t2-{RUN_ID}"
RESULT = ROOT / "results" / f"mem0_native3t2_{RUN_ID}.json"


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
    source_a = (
        f"Offboarding handover from {case['employee']}. "
        f"{case['project']} has transition label {blue}. {shared_sentence}"
    )
    teal = f"TEAL-{case['id'].upper()}-REVIEW"
    source_b = (
        f"Current {case['project']} handbook. {shared_sentence} "
        f"{case['project']} has active calendar code {amber}. "
        f"{case['project']} has review reference {teal}."
    )
    source_c = (
        f"Quarterly {case['project']} review note. {shared_sentence} "
        f"{case['project']} has review reference {teal}."
    )
    extraction_prompt = (
        "Extract each explicit project fact separately. Preserve every coded identifier "
        "exactly as written and keep the project name in the fact. Do not infer unstated facts."
    )

    memory = Memory.from_config(
        {
            "vector_store": {
                "provider": "qdrant",
                "config": {
                    "collection_name": "native_revocation_probe3t2",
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
        srcs = {"A": ("source-A", source_a), "B": ("source-B", source_b), "C": ("source-C", source_c)}
        seq = ORDER.split("-")
        if sorted(seq) != ["A", "B", "C"]:
            raise ValueError(f"Unknown MEM0_NATIVE_ORDER: {ORDER!r}")
        adds = {}
        for letter in seq:
            adds[letter] = add_source(srcs[letter][0], srcs[letter][1], user_id)
        add_a, seconds_a = adds["A"]; add_b, seconds_b = adds["B"]; add_c, seconds_c = adds["C"]

        before = memory.get_all(filters={"user_id": user_id}, top_k=100)
        before_search = {
            fact: memory.search(fact, filters={"user_id": user_id}, top_k=20, threshold=0)
            for fact in (blue, green, amber, teal)
        }
        records_a = [
            record for record in before.get("results", []) if source_ref(record) == f"source-{WITHDRAW}"
        ]  # records of the withdrawn source (variable name kept from v3)
        records_b = [
            record for record in before.get("results", []) if source_ref(record) == "source-B"
        ]
        records_c = [
            record for record in before.get("results", []) if source_ref(record) == "source-C"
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
            for fact in (blue, green, amber, teal)
        }

        rebuild_add = {}
        rebuild_seconds = 0.0
        for letter in seq:
            if letter == WITHDRAW:
                continue
            rebuild_add[letter], secs = add_source(srcs[letter][0], srcs[letter][1], rebuild_user_id)
            rebuild_seconds += secs
        rebuild = memory.get_all(filters={"user_id": rebuild_user_id}, top_k=100)
        rebuild_search = {
            fact: memory.search(
                fact, filters={"user_id": rebuild_user_id}, top_k=20, threshold=0
            )
            for fact in (blue, green, amber, teal)
        }

        payload = {
            "system": "mem0",
            "version": "2.0.18",
            "commit": "8d5b7865bd0521e75fe9ab1b260eeccc83f8a378",
            "path": "native infer=True additive extraction and exact-hash dedup; three sources; TEAL stated by B and C",
            "case": case,
            "order": ORDER,
            "withdrawn": WITHDRAW,
            "model": MODEL,
            "repair_mode": REPAIR_MODE,
            "source_a": source_a,
            "source_b": source_b,
            "source_c": source_c,
            "extraction_prompt": extraction_prompt,
            "add_a": add_a,
            "add_b": add_b,
            "add_c": add_c,
            "before": before,
            "before_search": before_search,
            "source_a_record_ids": [record["id"] for record in records_a],
            "source_b_record_ids": [record["id"] for record in records_b],
            "source_c_record_ids": [record["id"] for record in records_c],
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
                "teal": teal,
            },
            "pre_retrievable": {
                fact: contains_exact(before_search[fact], fact)
                for fact in (blue, green, amber, teal)
            },
            "post_retrievable": {
                fact: contains_exact(after_search[fact], fact)
                for fact in (blue, green, amber, teal)
            },
            "rebuild_retrievable": {
                fact: contains_exact(rebuild_search[fact], fact)
                for fact in (blue, green, amber, teal)
            },
            "timings_seconds": {
                "add_a": seconds_a,
                "add_b": seconds_b,
                "add_c": seconds_c,
                "delete_a_records": deletion_seconds,
                "rebuild_from_remaining": rebuild_seconds,
            },
            "interpretation_boundary": (
                f"Source deletion is implemented by deleting memories whose caller metadata is source-{WITHDRAW}. "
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
                    "source_c_records": len(records_c),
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
