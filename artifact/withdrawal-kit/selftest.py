#!/usr/bin/env python3
"""Checks that the kit is internally consistent and reproduces the paper's screening table. Exit code 1 on any failure."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from wkit.adapters import BUILTIN  # noqa: E402
from wkit.policy import SCORED, expected_decisions, keep  # noqa: E402
from wkit.replay import check, replay_scores  # noqa: E402
from wkit.runner import DATA, load_cases, run_events  # noqa: E402
from wkit.score import load_expected, score_results  # noqa: E402
from wkit import causal as causalmod  # noqa: E402
from wkit import sweep as sweepmod  # noqa: E402

results: list[tuple[bool, str]] = []


def ok(cond: bool, msg: str) -> None:
    results.append((bool(cond), msg))
    print(("PASS  " if cond else "FAIL  ") + msg)


# 1. data files match the manifest
man = json.loads((DATA / "MANIFEST.json").read_text())
bad = [f for f, h in man.items() if hashlib.sha256((DATA / f).read_bytes()).hexdigest() != h]
ok(not bad, f"data files match MANIFEST.json ({len(man)} files)" + (f"; changed: {bad}" if bad else ""))

# 2. the policy reproduces the stored expected decisions for every case and withdrawal
cases = load_cases()
exp = load_expected()
mism = [(c["id"], w) for c in cases for w in ("A", "B") if expected_decisions(c, w) != exp[c["id"]][w]]
ok(len(cases) == 40 and not mism, f"policy reproduces expected decisions for {len(cases)} cases x 2 withdrawals")
ok(keep([["A"], ["B"]], {"B"}) and not keep([["A"]], {"B"}) and not keep([["A", "B"]], {"B"}), "keep(): alternative survives one withdrawal, single-source and joint claims do not")

# 3. the fused record cannot be decided atomically
fx = json.loads((DATA / "fixtures" / "fused_record.json").read_text())
want = fx["expected_after_withdrawal"]
violations = {"keep_record": [c for c, d in want.items() if d == "drop"], "delete_record": [c for c, d in want.items() if d == "keep"]}
ok(all(violations.values()), f"fused record {fx['case']}: keeping it retains {violations['keep_record']}, deleting it loses {violations['delete_record']} (no atomic decision is correct)")

# 4. reference adapters behave as documented
def run(name: str) -> dict:
    return score_results(run_events(BUILTIN[name](), cases))["summary"]["stored"]

r = run("reference-rebuild")
ok(all(r[w]["eligible"] == 40 and r[w]["pass"] == 40 for w in "AB"), "reference-rebuild passes all 80 events")
f = run("reference-firstwriter")
ok(f["A"]["classes"]["alternative"]["violations"] == f["A"]["eligible"] > 0 and f["B"]["pass"] == f["B"]["eligible"] and f["A"]["classes"]["a_only"]["violations"] == 0,
   f"reference-firstwriter loses the shared claim in {f['A']['classes']['alternative']['violations']}/{f['A']['eligible']} events when A (first writer) is withdrawn, and passes when B is withdrawn")
s = run("reference-summary")
ok(s["A"]["classes"]["a_only"]["violations"] == s["A"]["eligible"] > 0 and s["B"]["classes"]["b_only"]["violations"] == s["B"]["eligible"] and
   all(s[w]["classes"]["alternative"]["violations"] == 0 for w in "AB"),
   f"reference-summary keeps withdrawn text in the merged summary in every event ({s['A']['classes']['a_only']['violations']}/{s['A']['eligible']} and {s['B']['classes']['b_only']['violations']}/{s['B']['eligible']}) and never loses the shared claim")

# 5. replay of the paper's stored runs equals the paper's screening table
for name, good, msg in check(replay_scores()):
    ok(good, f"replay {name} equals the paper's Table 3: {msg}")

# 6. replay of the paper's window sweep equals the paper's Table 6 and the figures quoted with it
for name, good, msg in sweepmod.check(sweepmod.load_events()):
    ok(good, f"sweep replay {name}: {msg}")
ok(len(json.loads((DATA / "sweep_cases.json").read_text())) == 40, "the sweep corpus has 40 cases")

# 7. replay of the paper's paired retrieval-intervention test equals the paper's figures
cev = causalmod.load_events()
ok(len(cev) == 440, "the intervention replay holds 440 stored events")
for name, good, msg in causalmod.check(cev):
    ok(good, f"causal replay {name}: {msg}")

bad = sum(1 for g, _ in results if not g)
print(f"\n{len(results) - bad} passed, {bad} failed")
sys.exit(1 if bad else 0)
