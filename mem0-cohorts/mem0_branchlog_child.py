#!/usr/bin/env python3
"""Branch-logging child: runs mem0_native_probe_v3.py unchanged for one case/order, with
(1) the mem0 logger captured at DEBUG (hash-skip lines) and (2) every LLM extraction call's
raw response captured, so the add-suppressing branch can be classified per event.
Writes results/branchlog/<run_id>.sidecar.json next to the probe's own result file."""
from __future__ import annotations
import json, logging, os, runpy, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent
PROBE = ROOT / "mem0_native_probe_v3.py"
RUN_ID = os.environ["MEM0_NATIVE_RUN_ID"]
OUT = ROOT / "results" / "branchlog"; OUT.mkdir(parents=True, exist_ok=True)
lines: list[str] = []; calls: list[dict] = []
class Cap(logging.Handler):
    def emit(self, r): lines.append(f"{r.name}|{r.levelname}|{r.getMessage()}")
h = Cap(); h.setLevel(logging.DEBUG)
lg = logging.getLogger("mem0"); lg.setLevel(logging.DEBUG); lg.addHandler(h)
from mem0 import Memory  # noqa: E402
_orig_from_config = Memory.from_config
def _patched_from_config(config):
    m = _orig_from_config(config)
    g = m.llm.generate_response
    def wrapped(*a, **kw):
        msgs = kw.get("messages") if "messages" in kw else (a[0] if a else None)
        r = g(*a, **kw)
        calls.append({"n": len(calls) + 1, "system": msgs[0]["content"][:120] if msgs else None,
                      "user_prompt": msgs[-1]["content"] if msgs else None, "response": r})
        return r
    m.llm.generate_response = wrapped
    return m
Memory.from_config = staticmethod(_patched_from_config)
try:
    runpy.run_path(str(PROBE), run_name="__main__")
finally:
    (OUT / f"{RUN_ID}.sidecar.json").write_text(json.dumps({"run_id": RUN_ID, "llm_calls": calls, "log_lines": lines}, indent=1) + "\n")
