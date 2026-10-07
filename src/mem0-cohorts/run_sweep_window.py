#!/usr/bin/env python3
"""Window sweep: does the Mem0 first-writer loss survive a growing store? (NEW; not a paper run.)

Fixes source order (A first, then B), the identical shared sentence and the extraction prompt of
mem0_native_probe_v3.py, and varies only what sits in the store before A and B arrive:
  kind=near  distractors about the SAME project, phrased like B's own sentences (should crowd the
             ten nearest memories shown to the extractor)
  kind=clone whole-message look-alikes of B's text (same project, new identifiers). A's record is
             verbatim the shared sentence, so `near` may never outrank it; `clone` can if Mem0
             retrieves by the whole incoming message. Check in_window before reading any rate.
  kind=far   distractors about OTHER projects in a different template (should not)
  N          number of distractors (stored with infer=False, tagged source-D, never withdrawn)
N=0 is one shared baseline row (kind "none"). For every event it records whether A's shared record
was inside the memories Mem0 itself retrieved for B's add (captured from the vector store's search
calls during B's add; the script's own search over B's text is kept only as a fallback and is
labelled in in_window_source), which branch handled B's shared sentence (extractor_omitted,
hash_skip, stored_twice; same classification as run_mem0_branchlog.py), and whether withdrawing A
by source tag loses the shared claim at the get_all surface. Analyse by in_window, not by N alone.

UNTESTED against real Mem0: control flow was only exercised against a stub. Smoke-test first and
inspect `retrieval_calls` in the output (limit, result count, hit rank) to confirm the capture works:
    SWEEP_CASES=ir01 SWEEP_N=10 SWEEP_KINDS=near python run_sweep_window.py
Run with the envs/mem0 interpreter (Python 3.12). Flags: --dry-run, --summary-only.
Config (env): SWEEP_MODEL (default mistral:latest), SWEEP_N (0,10,30,100), SWEEP_KINDS (near,clone,far),
SWEEP_CASES (default all), SWEEP_TAG, SWEEP_ROOT. Local Ollama only, as in the paper runs.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

os.environ["MEM0_TELEMETRY"] = "False"

from mem0 import Memory  # noqa: E402

HERE = Path(__file__).resolve().parent
BASE = Path(os.getenv("SWEEP_ROOT", str(HERE)))
CORPUS = HERE / "offboarding_corpus_v3.json"
MODEL = os.getenv("SWEEP_MODEL", "mistral:latest")
NS = [int(x) for x in os.getenv("SWEEP_N", "0,10,30,100").split(",")]
KINDS = [k for k in os.getenv("SWEEP_KINDS", "near,clone,far").split(",") if k]
ONLY = [c for c in os.getenv("SWEEP_CASES", "").split(",") if c]
TAG = os.getenv("SWEEP_TAG", re.sub(r"[^A-Za-z0-9.-]+", "-", MODEL))
OUT = BASE / "results" / "sweep"
STATE_ROOT = BASE / "state" / "sweep"
WINDOW = 10  # Mem0 2.0.18 shows the extractor the ten nearest stored memories (paper Section 4.2.2)
EXTRACTION_PROMPT = (
    "Extract each explicit project fact separately. Preserve every coded identifier "
    "exactly as written and keep the project name in the fact. Do not infer unstated facts."
)

_calls: list[dict] = []
_lines: list[str] = []


def contains(value: object, needle: str) -> bool:
    return needle.lower() in json.dumps(value).lower()


def source_ref(rec: dict) -> str | None:
    return (rec.get("metadata") or {}).get("source_ref")


def memory_config(state: Path) -> dict:
    return {
        "vector_store": {"provider": "qdrant", "config": {"collection_name": "native_revocation_probe",
                         "path": str(state / "qdrant"), "embedding_model_dims": 768, "on_disk": True}},
        "llm": {"provider": "ollama", "config": {"model": MODEL, "temperature": 0, "max_tokens": 1024,
                                                  "ollama_base_url": "http://localhost:11434"}},
        "embedder": {"provider": "ollama", "config": {"model": "nomic-embed-text:latest",
                     "embedding_dims": 768, "ollama_base_url": "http://localhost:11434"}},
        "history_db_path": str(state / "history.db"),
    }


def install_capture() -> None:
    class Cap(logging.Handler):
        def emit(self, r: logging.LogRecord) -> None:
            _lines.append(f"{r.name}|{r.levelname}|{r.getMessage()}")
    h = Cap(); h.setLevel(logging.DEBUG)
    lg = logging.getLogger("mem0"); lg.setLevel(logging.DEBUG); lg.addHandler(h)
    orig = Memory.from_config

    def patched(config):  # wrap every extraction call, as mem0_branchlog_child.py does
        m = orig(config)
        g = m.llm.generate_response

        def wrapped(*a, **kw):
            msgs = kw.get("messages") if "messages" in kw else (a[0] if a else None)
            r = g(*a, **kw)
            _calls.append({"user_prompt": msgs[-1]["content"] if msgs else None, "response": r})
            return r
        m.llm.generate_response = wrapped
        return m
    Memory.from_config = staticmethod(patched)


def extracted_texts(resp: object) -> list[str]:
    s = resp if isinstance(resp, str) else json.dumps(resp)
    s = re.sub(r"^```[a-z]*\n|\n```$", "", s.strip())
    try:
        d = json.loads(s, strict=False)
    except Exception:  # noqa: BLE001
        m = re.search(r"\{.*\}", s, re.S)
        try:
            d = json.loads(m.group(0), strict=False) if m else {}
        except Exception:  # noqa: BLE001
            d = {}
    mem = d.get("memory", []) if isinstance(d, dict) else []
    return [x.get("text", "") if isinstance(x, dict) else str(x) for x in mem]


def _payload(item: object) -> dict:
    if isinstance(item, dict):
        return item.get("payload") or item
    return getattr(item, "payload", None) or {}


def wrap_vector_search(memory: object, sink: list[dict]) -> bool:
    """Record every vector-store search Mem0 issues (limit and returned payloads) into sink."""
    vs = getattr(memory, "vector_store", None)
    if vs is None or not hasattr(vs, "search"):
        return False
    orig = vs.search

    def wrapped(*a, **kw):
        res = orig(*a, **kw)
        limit = kw.get("limit", kw.get("top_k"))
        sink.append({"limit": limit, "results": list(res) if res is not None else []})
        return res
    vs.search = wrapped
    return True


def retrieval_summary(sink: list[dict], green: str) -> list[dict]:
    """Per captured search: limit, result count, and rank of A's shared-claim record if it came back."""
    out = []
    for call in sink:
        rank = next((i + 1 for i, r in enumerate(call["results"])
                     if contains(_payload(r), green) and contains(_payload(r), "source-A")), None)
        out.append({"limit": call["limit"], "n_results": len(call["results"]), "rank_of_A_green": rank})
    return out


def make_distractors(case: dict, corpus: list[dict], kind: str, n: int) -> list[str]:
    cid, proj = case["id"].upper(), case["project"]
    if kind == "none" or n == 0:
        return []
    if kind == "near":  # mirrors both the shared sentence and B's calendar-code sentence
        return [
            f"{proj} has approved identifier DISTR-{cid}-N{k + 1:03d}." if k % 2 == 0
            else f"{proj} has active calendar code DISTR-{cid}-N{k + 1:03d}."
            for k in range(n)
        ]
    if kind == "clone":  # whole-message look-alikes of B's text with new identifiers, so they outrank
        # A's single-sentence record if Mem0 retrieves by the whole incoming message
        return [f"Current {proj} handbook. {proj} has approved identifier DISTR-{cid}-C{k + 1:03d}. "
                f"{proj} has active calendar code DISTR-{cid}-C{k + 1:03d}." for k in range(n)]
    if kind == "far":  # other projects, different template
        others = [c for c in corpus if c["id"] != case["id"]]
        return [f"{others[k % len(others)]['project']} has transition label DISTR-{cid}-F{k + 1:03d}."
                for k in range(n)]
    raise ValueError(kind)


def run_event(case: dict, corpus: list[dict], kind: str, n: int) -> dict:
    run_id = f"{TAG}-{case['id']}-{kind}-n{n:03d}"
    path = OUT / f"{run_id}.json"
    if path.exists():
        return json.loads(path.read_text())
    blue, green, amber, proj = case["blue"], case["green"], case["amber"], case["project"]
    shared = f"{proj} has approved identifier {green}."
    src_a = f"Offboarding handover from {case['employee']}. {proj} has transition label {blue}. {shared}"
    src_b = f"Current {proj} handbook. {shared} {proj} has active calendar code {amber}."
    state = STATE_ROOT / run_id
    if state.exists():
        shutil.rmtree(state)
    state.mkdir(parents=True)
    OUT.mkdir(parents=True, exist_ok=True)
    memory = Memory.from_config(memory_config(state))
    vs_calls: list[dict] = []
    captured = wrap_vector_search(memory, vs_calls)
    user = f"sweep-{run_id}"
    top = n + 100

    def add(label: str, text: str, infer: bool = True) -> dict:
        kw = {"prompt": EXTRACTION_PROMPT} if infer else {}
        return memory.add(text, user_id=user, metadata={"source_ref": label, "record_kind": "native_extraction"
                          if infer else "distractor"}, infer=infer, **kw)
    try:
        for text in make_distractors(case, corpus, kind, n):
            add("source-D", text, infer=False)
        add_a = add("source-A", src_a)
        # Fallback only: the script's own search over B's text. The primary measure is what Mem0
        # itself retrieved during B's add (captured below).
        near_b = memory.search(src_b, filters={"user_id": user}, top_k=top, threshold=0).get("results", [])
        rank = next((i + 1 for i, r in enumerate(near_b) if contains(r, green) and source_ref(r) == "source-A"), None)
        _calls.clear(); _lines.clear(); vs_calls.clear()
        add_b = add("source-B", src_b)
        retrieval = retrieval_summary(vs_calls, green)
        if captured and retrieval:
            in_window, in_window_source = any(c["rank_of_A_green"] is not None for c in retrieval), "captured"
        else:
            in_window, in_window_source = rank is not None and rank <= WINDOW, "own_search"
        b_call = next((c for c in _calls if c["user_prompt"] and "handbook" in c["user_prompt"].lower()), None)
        ext_b = extracted_texts(b_call["response"]) if b_call else []
        green_ext = any(green.lower() in t.lower() for t in ext_b)
        green_persisted_b = any(green.lower() in (r.get("memory") or "").lower() for r in add_b.get("results", []))
        hash_lines = [l for l in _lines if "Skipping duplicate memory (hash match)" in l]
        branch = "stored_twice" if green_persisted_b else ("hash_skip" if green_ext else "extractor_omitted")

        before = memory.get_all(filters={"user_id": user}, top_k=top).get("results", [])
        pre = {k: any(contains(r, v) for r in before) for k, v in (("blue", blue), ("green", green), ("amber", amber))}
        green_tags_before = sorted({source_ref(r) or "?" for r in before if contains(r, green)})
        t0 = perf_counter()
        deleted = [r["id"] for r in before if source_ref(r) == "source-A"]
        for rid in deleted:
            memory.delete(rid)
        delete_s = perf_counter() - t0
        after = memory.get_all(filters={"user_id": user}, top_k=top).get("results", [])
        post = {k: any(contains(r, v) for r in after) for k, v in (("blue", blue), ("green", green), ("amber", amber))}
        eligible = all(pre.values())
        out = {
            "run_id": run_id, "case": case["id"], "kind": kind, "n_distractors": n, "order": "A-B",
            "model": MODEL, "store_size_before_b": len(near_b),
            "rank_of_A_green_own_search": rank,
            "in_window": in_window, "in_window_source": in_window_source, "retrieval_calls": retrieval,
            "branch": branch, "green_extracted_by_B": green_ext, "green_persisted_under_B": green_persisted_b,
            "hash_match_lines": len(hash_lines), "extracted_B_texts": ext_b,
            "pre": pre, "post": post, "eligible": eligible, "green_tags_before": green_tags_before,
            "loss": bool(eligible and pre["green"] and not post["green"]),
            "residue_blue": bool(post["blue"]), "amber_lost": bool(pre["amber"] and not post["amber"]),
            "deleted_records": len(deleted), "delete_seconds": delete_s,
            "note": "surface = get_all listing; in_window_source says whether Mem0's own retrieval was captured",
        }
        path.write_text(json.dumps(out, indent=1) + "\n")
        return out
    finally:
        memory.close()


def summarise() -> dict:
    evs = [json.loads(p.read_text()) for p in sorted(OUT.glob(f"{TAG}-*.json"))] if OUT.exists() else []
    cells: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for e in evs:
        if e["eligible"]:
            cells[(e["kind"], e["n_distractors"])].append(e)
    table = []
    for (kind, n), es in sorted(cells.items()):
        win = [e for e in es if e["in_window"]]; out = [e for e in es if not e["in_window"]]
        table.append({"kind": kind, "n": n, "eligible": len(es),
                      "in_window": len(win), "loss_in_window": sum(e["loss"] for e in win),
                      "outside_window": len(out), "loss_outside_window": sum(e["loss"] for e in out),
                      "loss_total": sum(e["loss"] for e in es),
                      "branches": dict(Counter(e["branch"] for e in es)),
                      "in_window_source": dict(Counter(e["in_window_source"] for e in es))})
    summ = {"tag": TAG, "events_on_disk": len(evs), "eligible_events": sum(len(v) for v in cells.values()),
            "window": WINDOW, "cells": table,
            "note": "in_window_source 'own_search' means Mem0's retrieval was not captured for that event"}
    (OUT / f"summary-{TAG}.json").write_text(json.dumps(summ, indent=1) + "\n")
    print(f"{'kind':5} {'N':>4} {'elig':>5} {'inWin':>6} {'loss|in':>8} {'outWin':>7} {'loss|out':>9}  branches")
    for r in table:
        print(f"{r['kind']:5} {r['n']:>4} {r['eligible']:>5} {r['in_window']:>6} {r['loss_in_window']:>8} "
              f"{r['outside_window']:>7} {r['loss_outside_window']:>9}  {r['branches']}")
    return summ


def main() -> None:
    corpus = json.loads(CORPUS.read_text())
    cases = [c for c in corpus if not ONLY or c["id"] in ONLY]
    ns = sorted(set(NS))
    plan = [(c, k, n) for c in cases
            for k, n in ([("none", 0)] if 0 in ns else []) + [(k, n) for k in KINDS for n in ns if n > 0]]
    if "--summary-only" in sys.argv:
        summarise(); return
    print(f"tag={TAG} model={MODEL} cases={len(cases)} events={len(plan)} "
          f"({sum(1 for c, k, n in plan if not (OUT / f'{TAG}-{c['id']}-{k}-n{n:03d}.json').exists())} not yet on disk)")
    if "--dry-run" in sys.argv:
        return
    install_capture()
    for i, (c, k, n) in enumerate(plan, 1):
        try:
            e = run_event(c, corpus, k, n)
            print(f"[{i}/{len(plan)}] {c['id']} {k} n={n} in_window={e['in_window']} branch={e['branch']} loss={e['loss']}", flush=True)
        except Exception as ex:  # noqa: BLE001  one bad event must not stop an overnight sweep
            print(f"[{i}/{len(plan)}] {c['id']} {k} n={n} ERROR {type(ex).__name__}: {str(ex)[:160]}", flush=True)
    summarise()


if __name__ == "__main__":
    main()
