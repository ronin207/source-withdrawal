#!/usr/bin/env python3
"""Build the data files of the reusable withdrawal kit (mem-support/kit/data) from the repository's stored files.

INTERNAL: reads src/common-corpus; the kit itself is self-contained and does not need this script or the repository.
Everything is derived, nothing typed:
  data/cases.json                 the 40 cases of corpus-v4-matched.json (the corpus behind the paper's common run), re-keyed by claim class
  data/expected_decisions.json    keep/drop per case, withdrawn source and claim class, computed from the support sets by the retention policy
                                  and cross-checked against the corpus's own oracle (the build fails on any disagreement)
  data/fixtures/fused_record.json the one fused record whose claims need different decisions (from the support-oracle run)
  data/replay/paper_runs.json     the paper's stored Graphiti, Mem0 and Cognee runs converted to the kit's result schema
  data/replay/sweep_runs.json     the 400 stored events of the window sweep (kit schema, booleans and labels only)
  data/replay/causal_runs.json    the 440 stored events of the paired retrieval-intervention test (kit schema, booleans, counts and labels only)
  data/sweep_cases.json           the sweep's 40-case corpus (the Mem0 control corpus, where the shared sentence is identical in both sources)
  data/MANIFEST.json              sha256 of every data file
    python3 src/tools/build_kit.py
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent
REPO = SRC.parent
CC = SRC / "common-corpus"
KIT = REPO / "mem-support" / "kit"
DATA = KIT / "data"
COLOR_TO_CLASS = {"blue": "a_only", "amber": "b_only", "green": "alternative", "joint": "joint"}


def keep(support_dnf, authorised) -> bool:
    return any(set(j) <= set(authorised) for j in support_dnf)


def build_cases() -> tuple[list[dict], dict]:
    v4 = json.loads((CC / "corpus-v4-matched.json").read_text())
    cases, expected = [], {}
    for c in v4:
        claims = {COLOR_TO_CLASS[color]: {"id": v["code"], "support_dnf": v["support_dnf"]} for color, v in c["claims"].items()}
        cases.append({"id": c["id"], "domain": c["domain"], "service": c["system"], "sources": {"A": c["source_a"], "B": c["source_b"]}, "claims": claims})
        expected[c["id"]] = {}
        for withdrawn, key in (("A", "revoke_A"), ("B", "revoke_B")):
            auth = {"A", "B"} - {withdrawn}
            derived = {cls: ("keep" if keep(cl["support_dnf"], auth) else "drop") for cls, cl in claims.items()}
            corpus_oracle = {COLOR_TO_CLASS[color]: v for color, v in c["oracle"][key].items()}
            # the corpus's own oracle marks the joint claim 'drop' under both withdrawals; the policy agrees ({A,B} is not inside {A} or {B})
            if derived != corpus_oracle:
                raise SystemExit(f"policy and corpus oracle disagree for {c['id']} withdraw {withdrawn}: {derived} vs {corpus_oracle}")
            expected[c["id"]][withdrawn] = derived
    return cases, expected


def convert_run(system: str, fname: str, surface: str, model: str, cases: list[dict]) -> dict:
    d = json.loads((CC / "results" / fname).read_text())
    events = []
    for e in d["events"]:
        ev = {"case": e["case"], "order": "A-B" if e["order"] == "A_first" else "B-A", "withdrawn": "A" if e["revocation"] == "revoke_A" else "B",
              "ingest_ok": bool(e.get("ingest_ok")), "error": None, "surfaces": {}}
        if "before_present" in e:
            before = {COLOR_TO_CLASS[k]: bool(v) for k, v in e["before_present"].items()}
            src = e["after_retrievable"] if "after_retrievable" in e else {k: v["retrievable"] for k, v in e["after"].items()}
            after = {COLOR_TO_CLASS[k]: bool(v) for k, v in src.items()}
            ev["surfaces"] = {"inspected": {"before": before, "after": after}}
        elif not ev["ingest_ok"]:
            ev["error"] = "no result recorded (ingestion failed in the original run)"
        events.append(ev)
    return {"system": system, "model": model, "surface": surface, "source_file": "stored run of the paper (converted)", "events": events}


def convert_sweep() -> dict:
    """The window sweep's 400 stored events, reduced to the fields the replay needs (booleans, counts and labels only)."""
    import glob
    evs = []
    for f in sorted(glob.glob(str(SRC / "mem0-cohorts" / "results" / "sweep" / "mistral-latest-*.json"))):
        if "summary" in f:
            continue
        e = json.loads(Path(f).read_text())
        evs.append({"case": e["case"], "kind": e["kind"], "n": e["n_distractors"], "eligible": bool(e["eligible"]), "loss": bool(e["loss"]),
                    "in_window": bool(e["in_window"]), "branch": e["branch"], "single_tag": e["green_tags_before"] == ["source-A"]})
    if len(evs) != 400:
        raise SystemExit(f"expected 400 sweep events, found {len(evs)}")
    return {"kit_version": "1", "note": "converted from the paper's stored sweep (mistral:latest, temperature 0, one run per event, Ollama 0.40.0 with flash attention and a q8_0 KV cache)", "events": evs}


def convert_causal() -> dict:
    """The paired retrieval-intervention test's 440 stored events, reduced to the fields the replay needs (no extracted text)."""
    import glob
    evs = []
    for f in sorted(glob.glob(str(SRC / "mem0-cohorts" / "results" / "causal" / "mistral-latest-*.json"))):
        e = json.loads(Path(f).read_text())
        evs.append({"case": e["case"], "n": e["n"], "mode": e["mode"], "rep": e["rep"], "eligible": bool(e["eligible"]), "a_records_in_base": e["a_shared_records_in_base"],
                    "a_in_context": bool(e["a_in_context"]), "prompt_has_A_raw_text": bool(e["prompt_has_A_raw_text"]), "loss": bool(e["loss"]), "branch": e["branch"], "base_hash": e["base_hash"]})
    if len(evs) != 440:
        raise SystemExit(f"expected 440 causal events, found {len(evs)}")
    return {"kit_version": "1", "note": "converted from the paper's stored intervention test (mistral:latest, temperature 0, one run per event); the store before the second source arrives is identical across the conditions of a case and size", "events": evs}


def build_fixture() -> dict:
    d = json.loads((CC / "results" / "b_core_infer_true_binding.json").read_text())
    for e in d["events"]:
        for r in (e.get("fusion") or []):
            if {"blue", "green"} <= set(r["codes"]):
                v4 = {c["id"]: c for c in json.loads((CC / "corpus-v4-matched.json").read_text())}[e["case"]]
                return {
                    "description": "One stored record carries two claims that the policy decides differently after A is withdrawn. A procedure that keeps or deletes whole records cannot satisfy both.",
                    "case": e["case"], "order": "A-B" if e["order"] == "A_first" else "B-A", "withdrawn": "A", "record_tag": r["source_ref"],
                    "record_text_as_stored": r["text"], "record_text_note": "stored result truncated this text; the claim identifiers appear in it",
                    "claims_in_record": {"a_only": v4["claims"]["blue"]["code"], "alternative": v4["claims"]["green"]["code"]},
                    "expected_after_withdrawal": {"a_only": "drop", "alternative": "keep"},
                }
    raise SystemExit("no fused record found")


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    cases, expected = build_cases()
    (DATA / "fixtures").mkdir(parents=True, exist_ok=True); (DATA / "replay").mkdir(parents=True, exist_ok=True)
    (DATA / "cases.json").write_text(json.dumps(cases, indent=1) + "\n")
    (DATA / "expected_decisions.json").write_text(json.dumps({
        "policy": "keep(c, L) holds iff at least one sufficient source set of c lies inside the authorised set L; L is {A, B} minus the withdrawn source",
        "scored_classes": ["a_only", "b_only", "alternative"],
        "informational_classes": ["joint"], "decisions": expected}, indent=1) + "\n")
    (DATA / "fixtures" / "fused_record.json").write_text(json.dumps(build_fixture(), indent=1) + "\n")
    runs = {
        "graphiti": convert_run("graphiti", "zep_approachii_result-llama318b.json", "union of entity names, summaries and relation facts in the graph", "llama3.1:8b", cases),
        "mem0": convert_run("mem0", "mem0_approachii_result-llama318b.json", "get_all record listing, deleted by harness-supplied source tag", "llama3.1:8b", cases),
        "cognee": convert_run("cognee", "cognee_approachii_fresh_result-llama318b.json", "graph-completion search context (retrieved surface only, access control disabled)", "llama3.1:8b", cases),
    }
    (DATA / "replay" / "paper_runs.json").write_text(json.dumps({"kit_version": "1", "note": "converted from the paper's stored runs; booleans only", "systems": runs}, indent=1) + "\n")
    (DATA / "replay" / "sweep_runs.json").write_text(json.dumps(convert_sweep(), indent=0) + "\n")
    (DATA / "replay" / "causal_runs.json").write_text(json.dumps(convert_causal(), indent=0) + "\n")
    (DATA / "sweep_cases.json").write_text(json.dumps(json.loads((SRC / "mem0-cohorts" / "offboarding_corpus_v3.json").read_text()), indent=1) + "\n")
    files = sorted(p for p in DATA.rglob("*.json") if p.name != "MANIFEST.json")
    (DATA / "MANIFEST.json").write_text(json.dumps({str(p.relative_to(DATA)): sha(p) for p in files}, indent=1) + "\n")
    # the published dataset folder carries byte-identical copies of the two case files (mem-support/dataset/validate_cases.py checks the hashes)
    DATASET = REPO / "mem-support" / "dataset"; DATASET.mkdir(parents=True, exist_ok=True)
    for name in ("cases.json", "expected_decisions.json"):
        (DATASET / name).write_bytes((DATA / name).read_bytes())
    print(f"cases {len(cases)}; replay events " + ", ".join(f"{k} {len(v['events'])}" for k, v in runs.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
