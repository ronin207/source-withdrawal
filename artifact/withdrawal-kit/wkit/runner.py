"""Run an adapter over the corpus and record, per event, which claim identifiers are visible before and after withdrawal."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from . import KIT_VERSION
from .adapter import MemoryAdapter

DATA = Path(__file__).resolve().parent.parent / "data"


def load_cases(ids: list[str] | None = None) -> list[dict]:
    cases = json.loads((DATA / "cases.json").read_text())
    if ids:
        known = {c["id"] for c in cases}
        missing = [i for i in ids if i not in known]
        if missing:
            raise SystemExit(f"unknown case ids: {missing}")
        cases = [c for c in cases if c["id"] in ids]
    return cases


def present(text: str, identifier: str) -> bool:
    return identifier.lower() in text.lower()


def run_events(adapter: MemoryAdapter, cases: list[dict], order: str = "A-B", withdrawals: tuple[str, ...] = ("A", "B"),
               progress: Callable[[dict], None] | None = None) -> dict:
    if order not in ("A-B", "B-A"):
        raise ValueError("order must be 'A-B' or 'B-A'")
    seq = ("A", "B") if order == "A-B" else ("B", "A")
    events = []
    try:
        for case in cases:
            ids = {cls: c["id"] for cls, c in case["claims"].items()}
            for w in withdrawals:
                ev = {"case": case["id"], "order": order, "withdrawn": w, "ingest_ok": False, "error": None, "surfaces": {}}
                try:
                    adapter.reset(case["id"])
                    for s in seq:
                        adapter.ingest(s, case["sources"][s])
                    before = adapter.surfaces()
                    adapter.withdraw(w)
                    after = adapter.surfaces()
                    for name, text in before.items():
                        ev["surfaces"][name] = {"before": {cls: present(text, i) for cls, i in ids.items()},
                                                "after": {cls: present(after.get(name, ""), i) for cls, i in ids.items()}}
                    ev["ingest_ok"] = True
                except Exception as exc:  # one failed event must not stop a long run
                    ev["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
                events.append(ev)
                if progress:
                    progress(ev)
    finally:
        adapter.close()
    return {"kit_version": KIT_VERSION, "adapter": adapter.name, "meta": adapter.meta(), "order": order, "events": events}
