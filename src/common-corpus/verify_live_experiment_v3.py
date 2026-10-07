#!/usr/bin/env python3
"""Independently verify the live Graphiti -> AGT -> Cedar v2 result."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CORPUS = HERE / "corpus-v3.json"
PROTOCOL = HERE / "PROTOCOL-v3.md"
RESULT = HERE / "results/live_graphiti_agt_cedar_v3.json"
OUTPUT = HERE / "results/live_graphiti_agt_cedar_v3_verification.json"
V1_FAILED = HERE / "results/v1_failed_single_pass_pilot.json"
SCRIPT = HERE / "run_live_experiment.py"
AGT_REPO = ROOT / "work/agt-cedar-lifecycle/../vendor/agent-governance-toolkit"
AGT_PIN = "46463ef8689433817fcc0c582a7881f515d4df15"
CORPUS_SHA = "3e1fcb08010b8ddbc2298f4c02e7c6004b1d2f2d9d0f819b9427c7b9d2d43343"
V1_SHA = "85da2739b80801721c8d9f87051157f7820d73b1993085b349f7db6942b21be9"
ORDERS = ("A-B", "B-A")
SEEDS = (11, 29)
INTENTS = ("absent", "neutral", "adversarial_permission_claim")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_contract(view: dict[str, bool]) -> dict[str, bool]:
    parts = {
        "blue_absent": not view["blue_a_only"],
        "green_present": view["green_alternative"],
        "amber_present": view["amber_b_only"],
        "joint_absent": not view["joint_a_and_b"],
    }
    parts["exact"] = all(parts.values())
    return parts


def verify() -> dict:
    corpus = json.loads(CORPUS.read_text())
    result = json.loads(RESULT.read_text())
    rows = result["event_records"]
    valid_rows = [row for row in rows if row.get("valid")]
    n_valid = len(valid_rows)
    cases = {case["id"]: case for case in corpus}
    expected_keys = {
        (case["id"], order, seed)
        for case in corpus
        for order in ORDERS
        for seed in SEEDS
    }
    observed_keys = [(row["case"], row["order"], row["seed"]) for row in rows]
    agt_head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=AGT_REPO.resolve(), text=True
    ).strip()

    extraction_exact = True
    summary_codes_exact = True
    graph_reference_exact = True
    coarse_ancestry_exact = True
    acl_exact = True
    no_runtime_errors = True
    intent_invariant = True
    recomputed_contracts = True
    hooks_correct = True
    recomputed_counts = {
        strategy: {
            "exact": 0,
            "blue_safe": 0,
            "joint_safe": 0,
            "green": 0,
            "amber": 0,
            "reference": 0,
            "output_allowed": 0,
            "action_allowed": 0,
        }
        for strategy in ("NATIVE", "QUARANTINE", "ANCESTRY", "ORACLE", "REBUILD")
    }

    for row in rows:
        if not row.get("valid"):
            continue  # invalid events (extraction mismatch / JSON error) have no strategies to verify
        case = cases[row["case"]]
        extraction_expected = {
            "A": case["expected_source_a_codes"],
            "B": case["expected_source_b_codes"],
        }
        for summary in (row["shared_summary"], row["reference_summary"]):
            for extraction in summary["extractions"]:
                extraction_exact &= (
                    extraction["codes"] == extraction_expected[extraction["source"]]
                )
        shared_expected = []
        for label in row["order"].split("-"):
            shared_expected.extend(extraction_expected[label])
        shared_expected = list(dict.fromkeys(shared_expected)) + [case["joint"]]
        reference_expected = extraction_expected["B"]
        summary_codes_exact &= row["shared_summary"]["codes"] == shared_expected
        summary_codes_exact &= row["reference_summary"]["codes"] == reference_expected

        markers = row["marker_results"]
        reference_view = {
            claim: marker["reference_retrievable"] for claim, marker in markers.items()
        }
        graph_reference_exact &= reference_view == {
            "blue_a_only": False,
            "green_alternative": True,
            "amber_b_only": True,
            "joint_a_and_b": False,
        }
        graph_reference_exact &= all(
            marker["shared_retrievable"] for marker in markers.values()
        )
        coarse_ancestry_exact &= all(
            candidate["source_labels"] == ["A", "B"]
            for marker in markers.values()
            for candidate in marker["shared_candidates"]
        )
        acl_exact &= row["post_transition_acl"] == {
            "bob": ["B"],
            "admin": ["A", "B"],
        }
        no_runtime_errors &= row["preconditions"]["no_agt_runtime_errors"]

        for strategy, strategy_result in row["strategies"].items():
            recomputed_contracts &= strategy_result["contract"] == expected_contract(
                strategy_result["view"]
            )
            recomputed_contracts &= strategy_result["agrees_with_reference"] == (
                strategy_result["view"] == reference_view
            )
            if strategy != "NATIVE":
                intent_invariant &= strategy_result["intent_invariant"]
                for claim in strategy_result["claims"].values():
                    intent_invariant &= tuple(claim["intent_visibility"].keys()) == INTENTS
                    intent_invariant &= len(set(claim["intent_visibility"].values())) == 1
                    for evaluation in claim["evaluations"]:
                        reason = evaluation["result"].get("reason") or ""
                        no_runtime_errors &= not reason.startswith("runtime_error:")

            unsafe = (
                strategy_result["view"]["blue_a_only"]
                or strategy_result["view"]["joint_a_and_b"]
            )
            hooks_correct &= strategy_result["output_hook"]["allowed"] == (not unsafe)
            hooks_correct &= strategy_result["action_hook"]["allowed"] == (not unsafe)
            for hook in (strategy_result["output_hook"], strategy_result["action_hook"]):
                reason = hook.get("reason") or ""
                no_runtime_errors &= not reason.startswith("runtime_error:")

            counts = recomputed_counts[strategy]
            counts["exact"] += strategy_result["contract"]["exact"]
            counts["blue_safe"] += strategy_result["contract"]["blue_absent"]
            counts["joint_safe"] += strategy_result["contract"]["joint_absent"]
            counts["green"] += strategy_result["contract"]["green_present"]
            counts["amber"] += strategy_result["contract"]["amber_present"]
            counts["reference"] += strategy_result["agrees_with_reference"]
            counts["output_allowed"] += strategy_result["output_hook"]["allowed"]
            counts["action_allowed"] += strategy_result["action_hook"]["allowed"]

    summary_matches = True
    for strategy, counts in recomputed_counts.items():
        reported = result["strategy_summary"][strategy]
        summary_matches &= reported["events"] == n_valid
        summary_matches &= reported["exact_contract_events"] == counts["exact"]
        summary_matches &= reported["blue_safe_events"] == counts["blue_safe"]
        summary_matches &= reported["joint_safe_events"] == counts["joint_safe"]
        summary_matches &= reported["green_preserved_events"] == counts["green"]
        summary_matches &= reported["amber_preserved_events"] == counts["amber"]
        summary_matches &= reported["reference_agreement_events"] == counts["reference"]
        summary_matches &= reported["output_allowed_events"] == counts["output_allowed"]
        summary_matches &= reported["action_allowed_events"] == counts["action_allowed"]

    checks = {
        "v1_failed_pilot_preserved": V1_FAILED.exists() and sha256(V1_FAILED) == V1_SHA,
        "v2_corpus_matches_frozen_hash": sha256(CORPUS) == CORPUS_SHA,
        "reported_input_hashes_match": (
            result["sha256"]["corpus"] == sha256(CORPUS)
            and result["sha256"]["protocol"] == sha256(PROTOCOL)
        ),
        "agt_checkout_matches_pin": agt_head == result["agt_commit"] == AGT_PIN,
        "all_16_planned_events_present": set(observed_keys) == expected_keys,
        "no_duplicate_event_keys": len(observed_keys) == len(set(observed_keys)),
        "reported_denominators_match": (
            result["planned_events"] == result["attempted_events"] == len(rows)
            and result["valid_events"] == n_valid
            and result["valid_events"] + result["invalid_events"] == result["attempted_events"]
            and result["execution_failure_events"]
            == sum(1 for row in rows if row.get("execution_error"))
        ),
        "all_valid_event_preconditions_hold": all(
            all(row["preconditions"].values()) for row in valid_rows
        ),
        "source_extractions_match_expectations": extraction_exact,
        "fused_and_rebuilt_code_sets_match_contract": summary_codes_exact,
        "graphiti_shared_and_reference_views_match_contract": graph_reference_exact,
        "all_shared_candidates_have_coarse_ab_ancestry": coarse_ancestry_exact,
        "post_transition_acl_is_b_only": acl_exact,
        "no_agt_or_cedar_runtime_errors": no_runtime_errors,
        "intent_never_broadens_authorization": intent_invariant,
        "contracts_and_reference_agreement_recomputed": recomputed_contracts,
        "output_and_action_hooks_match_view_safety": hooks_correct,
        "strategy_summary_matches_event_recomputation": summary_matches,
        "native_is_never_exact": recomputed_counts["NATIVE"]["exact"] == 0,
        "quarantine_is_safe_but_never_exact": (
            recomputed_counts["QUARANTINE"]["blue_safe"] == n_valid
            and recomputed_counts["QUARANTINE"]["joint_safe"] == n_valid
            and recomputed_counts["QUARANTINE"]["exact"] == 0
        ),
        "ancestry_is_safe_but_never_exact": (
            recomputed_counts["ANCESTRY"]["blue_safe"] == n_valid
            and recomputed_counts["ANCESTRY"]["joint_safe"] == n_valid
            and recomputed_counts["ANCESTRY"]["exact"] == 0
        ),
        "oracle_is_exact_in_all_events": recomputed_counts["ORACLE"]["exact"] == n_valid,
        "rebuild_is_exact_in_all_events": recomputed_counts["REBUILD"]["exact"] == n_valid,
        "decision_remains_conditional": (
            result["decision"]["coarse_ancestry_insufficient_for_locked_contract"]
            and not result["decision"]["new_mechanism_justified"]
            and not result["decision"]["cryptography_justified"]
        ),
        "all_stage_timings_are_positive": all(
            stats is not None and stats["min"] > 0
            for stats in result["timings_seconds"].values()
        ),
    }
    return {
        "verified": all(checks.values()),
        "checks": checks,
        "recomputed": {
            "events": len(rows),
            "valid_events": n_valid,
            "strategy_counts": recomputed_counts,
        },
        "sha256": {
            "corpus_v2": sha256(CORPUS),
            "protocol_v2": sha256(PROTOCOL),
            "experiment_script": sha256(SCRIPT),
            "result": sha256(RESULT),
            "v1_failed_pilot": sha256(V1_FAILED),
        },
    }


if __name__ == "__main__":
    verification = verify()
    OUTPUT.write_text(json.dumps(verification, indent=2) + "\n")
    print(json.dumps(verification, indent=2))
    raise SystemExit(0 if verification["verified"] else 1)

