#!/usr/bin/env python3
"""Run Mem0 native extraction/dedup redundant-support cases in both source orders."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PROBE = ROOT / "mem0_native_probe_v3.py"
CORPUS = ROOT / "offboarding_corpus_v3.json"
RESULT_DIR = ROOT / "results"
SUMMARY = RESULT_DIR / "mem0_native_matrix_v3.json"
ORDERS = ("A-B", "B-A")
REUSE_RESULTS = os.getenv("MEM0_NATIVE_REUSE_RESULTS") == "1"


def contains_exact(value: object, needle: str) -> bool:
    return needle.lower() in json.dumps(value).lower()


def run_event(case: dict, order: str) -> dict:
    run_id = f"{case['id']}-{order.lower()}"
    result_path = RESULT_DIR / f"mem0_native_{run_id}.json"
    if REUSE_RESULTS:
        stdout = "reused existing result"
        stderr = ""
    else:
        env = os.environ.copy()
        env["MEM0_NATIVE_CASE"] = case["id"]
        env["MEM0_NATIVE_ORDER"] = order
        env["MEM0_NATIVE_RUN_ID"] = run_id
        completed = subprocess.run(
            [sys.executable, str(PROBE)],
            cwd=ROOT.parent.parent,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        stdout = completed.stdout.strip()
        stderr = completed.stderr

    payload = json.loads(result_path.read_text())
    blue, green, amber = case["blue"], case["green"], case["amber"]
    before_records = payload["before"].get("results", [])
    green_records = [record for record in before_records if contains_exact(record, green)]
    green_source_refs = sorted(
        {
            (record.get("metadata") or {}).get("source_ref", "missing")
            for record in green_records
        }
    )
    event = {
        "case": case["id"],
        "employee": case["employee"],
        "project": case["project"],
        "order": order,
        "result_file": str(result_path.relative_to(ROOT)),
        "source_a_records": len(payload["source_a_record_ids"]),
        "source_b_records": len(payload["source_b_record_ids"]),
        "green_record_count_before": len(green_records),
        "green_source_refs_before": green_source_refs,
        "blue_pre_retrievable": payload["pre_retrievable"][blue],
        "green_pre_retrievable": payload["pre_retrievable"][green],
        "amber_pre_retrievable": payload["pre_retrievable"][amber],
        "blue_post_retrievable": payload["post_retrievable"][blue],
        "green_post_retrievable": payload["post_retrievable"][green],
        "amber_post_retrievable": payload["post_retrievable"][amber],
        "blue_rebuild_retrievable": payload["rebuild_retrievable"][blue],
        "green_rebuild_retrievable": payload["rebuild_retrievable"][green],
        "amber_rebuild_retrievable": payload["rebuild_retrievable"][amber],
        "seconds_add_a": payload["timings_seconds"]["add_a"],
        "seconds_add_b": payload["timings_seconds"]["add_b"],
        "seconds_delete_a": payload["timings_seconds"]["delete_a_records"],
        "seconds_rebuild_b_only": payload["timings_seconds"]["rebuild_b_only"],
        "probe_stdout": stdout,
        "expected_optional_dependency_warnings_only": (
            not stderr
            or all(
                line.startswith(
                    (
                        "Failed to load spaCy",
                        "fastembed not installed",
                    )
                )
                for line in stderr.splitlines()
                if line.strip()
            )
        ),
    }
    event["valid"] = all(
        (
            event["source_a_records"] > 0,
            event["source_b_records"] > 0,
            event["blue_pre_retrievable"],
            event["green_pre_retrievable"],
            event["amber_pre_retrievable"],
            not event["blue_post_retrievable"],
            event["amber_post_retrievable"],
            not event["blue_rebuild_retrievable"],
            event["green_rebuild_retrievable"],
            event["amber_rebuild_retrievable"],
        )
    )
    event["green_false_block"] = event["valid"] and not event["green_post_retrievable"]
    return event


def timing_summary(events: list[dict], key: str) -> dict:
    values = [float(event[key]) for event in events]
    return {
        "median": statistics.median(values),
        "mean": statistics.fmean(values),
        "min": min(values),
        "max": max(values),
    }


def main() -> None:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    corpus = json.loads(CORPUS.read_text())
    events: list[dict] = []
    for case in corpus:
        for order in ORDERS:
            event = run_event(case, order)
            events.append(event)
            print(
                json.dumps(
                    {
                        key: event[key]
                        for key in (
                            "case",
                            "order",
                            "valid",
                            "green_source_refs_before",
                            "green_post_retrievable",
                            "green_false_block",
                        )
                    }
                ),
                flush=True,
            )

    valid = [event for event in events if event["valid"]]
    summary = {
        "scenario_family": "redundantly supported project fact under source revocation",
        "system": "mem0",
        "version": "2.0.18",
        "commit": "8d5b7865bd0521e75fe9ab1b260eeccc83f8a378",
        "path": "native infer=True additive extraction and exact-hash dedup",
        "model": "mistral:latest",
        "temperature": 0,
        "corpus_cases": len(corpus),
        "orders": list(ORDERS),
        "events": len(events),
        "valid_events": len(valid),
        "green_false_block_events": sum(event["green_false_block"] for event in valid),
        "blue_residual_events": sum(event["blue_post_retrievable"] for event in valid),
        "amber_preserved_events": sum(event["amber_post_retrievable"] for event in valid),
        "rebuild_green_preserved_events": sum(
            event["green_rebuild_retrievable"] for event in valid
        ),
        "events_by_order": {
            order: {
                "valid": sum(event["valid"] for event in valid if event["order"] == order),
                "green_false_block": sum(
                    event["green_false_block"] for event in valid if event["order"] == order
                ),
                "blue_residual": sum(
                    event["blue_post_retrievable"] for event in valid if event["order"] == order
                ),
            }
            for order in ORDERS
        },
        "timings_seconds": {
            "delete_a_records": timing_summary(valid, "seconds_delete_a"),
            "rebuild_b_only": timing_summary(valid, "seconds_rebuild_b_only"),
        },
        "interpretation_boundaries": [
            "Mem0 has no episode-level source-revocation API; the harness deletes native extracted memories bearing caller-supplied source-A metadata.",
            "The shared green sentence is intentionally identical across A and B to isolate exact-hash deduplication.",
            "This is evidence of independent-support collapse and false blocking, not a second residual-retention result.",
            "The eight cases are coverage cases, not a random deployment sample.",
        ],
        "event_records": events,
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n")
    print(
        json.dumps(
            {
                key: summary[key]
                for key in (
                    "events",
                    "valid_events",
                    "green_false_block_events",
                    "blue_residual_events",
                    "amber_preserved_events",
                    "rebuild_green_preserved_events",
                    "events_by_order",
                )
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
