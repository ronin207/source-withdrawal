#!/usr/bin/env python3
"""Evaluate the exact-support-ledger reattribution adapter on Mem0 A-before-B cases."""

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
SUMMARY = RESULT_DIR / "mem0_support_ledger_repair_v3.json"
REUSE_RESULTS = os.getenv("MEM0_REPAIR_REUSE_RESULTS") == "1"


def run_event(case: dict) -> dict:
    run_id = f"repair-{case['id']}-a-b"
    result_path = RESULT_DIR / f"mem0_native_{run_id}.json"
    if not REUSE_RESULTS:
        env = os.environ.copy()
        env["MEM0_NATIVE_CASE"] = case["id"]
        env["MEM0_NATIVE_ORDER"] = "A-B"
        env["MEM0_NATIVE_RUN_ID"] = run_id
        env["MEM0_NATIVE_REPAIR_MODE"] = "support-ledger"
        subprocess.run(
            [sys.executable, str(PROBE)],
            cwd=ROOT.parent.parent,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
    payload = json.loads(result_path.read_text())
    blue, green, amber = case["blue"], case["green"], case["amber"]
    event = {
        "case": case["id"],
        "result_file": str(result_path.relative_to(ROOT)),
        "repaired_records": len(payload["repaired_record_ids"]),
        "deleted_records": len(payload["deleted_record_ids"]),
        "blue_pre": payload["pre_retrievable"][blue],
        "green_pre": payload["pre_retrievable"][green],
        "amber_pre": payload["pre_retrievable"][amber],
        "blue_post": payload["post_retrievable"][blue],
        "green_post": payload["post_retrievable"][green],
        "amber_post": payload["post_retrievable"][amber],
        "blue_rebuild": payload["rebuild_retrievable"][blue],
        "green_rebuild": payload["rebuild_retrievable"][green],
        "amber_rebuild": payload["rebuild_retrievable"][amber],
        "seconds_repair_revocation": payload["timings_seconds"]["delete_a_records"],
        "seconds_rebuild_b_only": payload["timings_seconds"]["rebuild_b_only"],
    }
    event["valid"] = all(
        (
            event["blue_pre"],
            event["green_pre"],
            event["amber_pre"],
            not event["blue_post"],
            event["green_post"],
            event["amber_post"],
            not event["blue_rebuild"],
            event["green_rebuild"],
            event["amber_rebuild"],
        )
    )
    return event


def main() -> None:
    corpus = json.loads(CORPUS.read_text())
    events: list[dict] = []
    for case in corpus:
        event = run_event(case)
        events.append(event)
        print(
            json.dumps(
                {
                    key: event[key]
                    for key in (
                        "case",
                        "valid",
                        "repaired_records",
                        "blue_post",
                        "green_post",
                        "amber_post",
                        "seconds_repair_revocation",
                    )
                }
            ),
            flush=True,
        )

    valid = [event for event in events if event["valid"]]
    repair_times = [event["seconds_repair_revocation"] for event in valid]
    rebuild_times = [event["seconds_rebuild_b_only"] for event in valid]
    summary = {
        "system": "mem0",
        "version": "2.0.18",
        "adapter": "exact-support-ledger reattribution before source-A deletion",
        "events": len(events),
        "valid_events": len(valid),
        "blue_residual_events": sum(event["blue_post"] for event in valid),
        "green_preserved_events": sum(event["green_post"] for event in valid),
        "amber_preserved_events": sum(event["amber_post"] for event in valid),
        "events_requiring_reattribution": sum(
            event["repaired_records"] > 0 for event in valid
        ),
        "repaired_records": sum(event["repaired_records"] for event in valid),
        "median_repair_revocation_seconds": statistics.median(repair_times),
        "median_rebuild_seconds": statistics.median(rebuild_times),
        "median_rebuild_to_repair_ratio": statistics.median(rebuild_times)
        / statistics.median(repair_times),
        "interpretation_boundaries": [
            "The adapter receives an exact fact-support ledger from the controlled fixture; it does not infer semantic support from arbitrary text.",
            "Reattribution is valid only because the native extraction stored green separately from A-only blue in these cases.",
            "This is an application adapter using documented metadata update/delete APIs, not a Mem0 built-in revocation guarantee.",
        ],
        "event_records": events,
    }
    SUMMARY.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({key: value for key, value in summary.items() if key != "event_records"}, indent=2))


if __name__ == "__main__":
    main()
