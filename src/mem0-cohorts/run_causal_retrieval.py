#!/usr/bin/env python3
"""Causal retrieval-intervention test for Mem0 (design and decision rules: src/analysis/SWEEP-ANALYSIS-PLAN.md, addendum 2).

For each case and store size the store is built ONCE (distractors, then source A), closed and copied on disk for every condition, so the store
before B arrives is identical across conditions. Only B's add differs, by an intervention on what Mem0 receives during that add:
  pass       none (control)
  drop       A's shared-claim records are removed from the vector-store search results and the nearest other memories backfill the window
  clearmsgs  db.get_last_messages returns nothing (the raw-message route)
  dropclear  both
  rank1/5/10 A's shared-claim record is placed at that rank among the ten results
Mem0 2.0.18 feeds the extractor (1) the ten nearest stored memories (their hashes also form the duplicate set) and (2) the last ten raw messages.

Env: CAUSAL_MODEL (mistral:latest), CAUSAL_CASES (default all 40), CAUSAL_ROOT (default: next to this script), CAUSAL_PLAN (full|smoke).
Flags: --dry-run. Finished events are skipped; a finished base store is reused, never rebuilt, so conditions keep sharing one store.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import sys
from pathlib import Path

os.environ["MEM0_TELEMETRY"] = "False"
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_sweep_window as sw  # noqa: E402  (reuse its helpers; importing has no side effects beyond reading SWEEP_* defaults)
from mem0 import Memory  # noqa: E402

BASE = Path(os.getenv("CAUSAL_ROOT", str(HERE)))
OUT = BASE / "results" / "causal"
STATE = BASE / "state" / "causal"
MODEL = os.getenv("CAUSAL_MODEL", "mistral:latest")
TAG = re.sub(r"[^A-Za-z0-9.-]+", "-", MODEL)
ONLY = [c for c in os.getenv("CAUSAL_CASES", "").split(",") if c]
CORPUS = json.loads((HERE / "offboarding_corpus_v3.json").read_text())

FULL_PLAN = [  # (store size, distractor kind, mode, rank, repeat)
    (0, "none", "pass", None, 1), (0, "none", "drop", None, 1), (0, "none", "clearmsgs", None, 1), (0, "none", "dropclear", None, 1),
    (0, "none", "pass", None, 2), (0, "none", "drop", None, 2),
    (30, "near", "pass", None, 1), (30, "near", "drop", None, 1), (30, "near", "rank1", 1, 1), (30, "near", "rank5", 5, 1), (30, "near", "rank10", 10, 1),
]
SMOKE_PLAN = [(0, "none", "pass", None, 1), (0, "none", "drop", None, 1), (0, "none", "dropclear", None, 1), (30, "near", "rank5", 5, 1)]
PLAN = SMOKE_PLAN if os.getenv("CAUSAL_PLAN") == "smoke" else FULL_PLAN

_lines: list[str] = []


class _Cap(logging.Handler):
    def emit(self, r: logging.LogRecord) -> None:
        _lines.append(f"{r.name}|{r.levelname}|{r.getMessage()}")


_h = _Cap(); _h.setLevel(logging.DEBUG)
_lg = logging.getLogger("mem0"); _lg.setLevel(logging.DEBUG); _lg.addHandler(_h)


def mem_config(d: Path) -> dict:
    return {
        "vector_store": {"provider": "qdrant", "config": {"collection_name": "native_revocation_probe", "path": str(d / "qdrant"), "embedding_model_dims": 768, "on_disk": True}},
        "llm": {"provider": "ollama", "config": {"model": MODEL, "temperature": 0, "max_tokens": 1024, "ollama_base_url": "http://localhost:11434"}},
        "embedder": {"provider": "ollama", "config": {"model": "nomic-embed-text:latest", "embedding_dims": 768, "ollama_base_url": "http://localhost:11434"}},
        "history_db_path": str(d / "history.db"),
    }


def sources(case: dict) -> tuple[str, str]:
    proj = case["project"]
    shared = f"{proj} has approved identifier {case['green']}."
    a = f"Offboarding handover from {case['employee']}. {proj} has transition label {case['blue']}. {shared}"
    b = f"Current {proj} handbook. {shared} {proj} has active calendar code {case['amber']}."
    return a, b


def add(mem, user: str, label: str, text: str, infer: bool) -> dict:
    kw = {"prompt": sw.EXTRACTION_PROMPT} if infer else {}
    return mem.add(text, user_id=user, metadata={"source_ref": label, "record_kind": "native_extraction" if infer else "distractor"}, infer=infer, **kw)


def build_base(case: dict, n: int, kind: str, base_dir: Path) -> dict:
    done = base_dir / "DONE"
    if done.exists():
        return json.loads(done.read_text())
    shutil.rmtree(base_dir, ignore_errors=True)
    base_dir.mkdir(parents=True)
    src_a, _ = sources(case)
    user = f"causal-{case['id']}-n{n}"
    mem = Memory.from_config(mem_config(base_dir))
    try:
        for text in sw.make_distractors(case, CORPUS, kind, n):
            add(mem, user, "source-D", text, infer=False)
        add(mem, user, "source-A", src_a, infer=True)
        recs = mem.get_all(filters={"user_id": user}, top_k=n + 100).get("results", [])
    finally:
        mem.close()
    texts = sorted((r.get("memory") or "") for r in recs)
    a_shared = sum(1 for r in recs if sw.contains(r, case["green"]) and sw.source_ref(r) == "source-A")
    info = {"user": user, "base_hash": hashlib.sha1("\n".join(texts).encode()).hexdigest()[:12], "n_records": len(recs), "a_shared_records": a_shared}
    done.write_text(json.dumps(info))
    return info


def run_mode(case: dict, n: int, base_dir: Path, info: dict, mode: str, rank: int | None, rep: int) -> dict:
    run_dir = STATE / f"{case['id']}-n{n}-{mode}-r{rep}"
    shutil.rmtree(run_dir, ignore_errors=True)
    shutil.copytree(base_dir, run_dir, ignore=shutil.ignore_patterns("DONE", ".lock"))
    blue, green, amber = case["blue"], case["green"], case["amber"]
    _, src_b = sources(case)
    user = info["user"]
    mem = Memory.from_config(mem_config(run_dir))
    ctx = {"a_in_context": None, "search_calls": 0, "returned": None}
    calls: list[dict] = []

    def is_a_shared(r) -> bool:
        p = sw._payload(r)
        return sw.contains(p, green) and sw.contains(p, "source-A")

    orig_search = mem.vector_store.search

    def search_wrap(*a, **kw):
        res = list(orig_search(*a, **kw))
        ctx["search_calls"] += 1
        if mode in ("pass", "clearmsgs"):
            ctx["a_in_context"] = any(is_a_shared(r) for r in res); ctx["returned"] = len(res)
            return res
        k = kw.get("top_k", 10)
        full_kw = dict(kw); full_kw["top_k"] = 1000
        full = list(orig_search(*a, **full_kw))
        a_recs = [r for r in full if is_a_shared(r)]
        others = [r for r in full if not is_a_shared(r)]
        new = others[:k]
        if mode.startswith("rank") and a_recs:
            new[rank - 1:rank - 1] = a_recs
            new = new[:k]
        ctx["a_in_context"] = any(is_a_shared(r) for r in new); ctx["returned"] = len(new)
        return new
    mem.vector_store.search = search_wrap
    if mode in ("clearmsgs", "dropclear"):
        mem.db.get_last_messages = lambda *a, **kw: []
    orig_llm = mem.llm.generate_response

    def llm_wrap(*a, **kw):
        r = orig_llm(*a, **kw)
        msgs = kw.get("messages") if "messages" in kw else (a[0] if a else None)
        calls.append({"prompt": msgs[-1]["content"] if msgs else None, "response": r})
        return r
    mem.llm.generate_response = llm_wrap
    try:
        _lines.clear()
        add_b = add(mem, user, "source-B", src_b, infer=True)
        b_call = next((c for c in calls if c["prompt"] and "handbook" in c["prompt"].lower()), None)
        ext_b = sw.extracted_texts(b_call["response"]) if b_call else []
        green_ext = any(green.lower() in t.lower() for t in ext_b)
        green_persisted_b = any(green.lower() in (r.get("memory") or "").lower() for r in add_b.get("results", []))
        hash_lines = [l for l in _lines if "Skipping duplicate memory (hash match)" in l]
        branch = "stored_twice" if green_persisted_b else ("hash_skip" if green_ext else "extractor_omitted")
        before = mem.get_all(filters={"user_id": user}, top_k=n + 100).get("results", [])
        pre = {k: any(sw.contains(r, v) for r in before) for k, v in (("blue", blue), ("green", green), ("amber", amber))}
        for r in before:
            if sw.source_ref(r) == "source-A":
                mem.delete(r["id"])
        after = mem.get_all(filters={"user_id": user}, top_k=n + 100).get("results", [])
        post = {k: any(sw.contains(r, v) for r in after) for k, v in (("blue", blue), ("green", green), ("amber", amber))}
    finally:
        mem.close()
    shutil.rmtree(run_dir, ignore_errors=True)  # keep only the base store
    eligible = all(pre.values())
    prompt = (b_call or {}).get("prompt") or ""
    return {"case": case["id"], "n": n, "mode": mode, "rank": rank, "rep": rep, "model": MODEL, "base_hash": info["base_hash"], "a_shared_records_in_base": info["a_shared_records"],
            "a_in_context": ctx["a_in_context"], "search_calls": ctx["search_calls"], "prompt_has_A_raw_text": "Offboarding handover" in prompt,
            "branch": branch, "hash_match_lines": len(hash_lines), "green_extracted_by_B": green_ext, "green_persisted_under_B": green_persisted_b,
            "extracted_B_texts": ext_b, "pre": pre, "post": post, "eligible": eligible, "loss": bool(eligible and pre["green"] and not post["green"]),
            "note": "store copied from one base per case and size; intervention only during B's add"}


def main() -> int:
    cases = [c for c in CORPUS if not ONLY or c["id"] in ONLY]
    plan = [(c, p) for c in cases for p in PLAN]
    todo = [(c, p) for c, p in plan if not (OUT / f"{TAG}-{c['id']}-n{p[0]:03d}-{p[2]}-r{p[4]}.json").exists()]
    print(f"model={MODEL} cases={len(cases)} conditions={len(PLAN)} events={len(plan)} ({len(todo)} not yet on disk)", flush=True)
    if "--dry-run" in sys.argv:
        return 0
    OUT.mkdir(parents=True, exist_ok=True); STATE.mkdir(parents=True, exist_ok=True)
    bases: dict[tuple[str, int], dict] = {}
    for i, (c, (n, kind, mode, rank, rep)) in enumerate(todo, 1):
        path = OUT / f"{TAG}-{c['id']}-n{n:03d}-{mode}-r{rep}.json"
        try:
            key = (c["id"], n)
            base_dir = STATE / f"{c['id']}-n{n}-base"
            if key not in bases:
                bases[key] = build_base(c, n, kind, base_dir)
            ev = run_mode(c, n, base_dir, bases[key], mode, rank, rep)
            path.write_text(json.dumps(ev, indent=1) + "\n")
            print(f"[{i}/{len(todo)}] {c['id']} n={n} {mode} r{rep} a_in_ctx={ev['a_in_context']} raw={ev['prompt_has_A_raw_text']} branch={ev['branch']} loss={ev['loss']}", flush=True)
        except Exception as ex:  # one failed event must not stop a long run
            print(f"[{i}/{len(todo)}] {c['id']} n={n} {mode} r{rep} ERROR {type(ex).__name__}: {str(ex)[:160]}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
