#!/usr/bin/env python3
"""Two-sided source-withdrawal test for agent-memory systems. Standard library only (a live adapter needs its own system installed).

    python3 run_kit.py selftest                                   # integrity, policy, reference adapters, replay of the paper's runs
    python3 run_kit.py replay [--check]                           # re-score the paper's stored runs (no models), print the screening table
    python3 run_kit.py run --adapter reference-firstwriter        # run a built-in or custom adapter over the 40 cases, write results and a report
    python3 run_kit.py run --adapter mem0 --cases ir01,sh01       # live Mem0 (needs mem0ai and a local Ollama server)
    python3 run_kit.py run --adapter mypkg.mymod:MyAdapter        # your own system: subclass wkit.adapter.MemoryAdapter
    python3 run_kit.py score results/<file>.json                  # re-score and rewrite the reports for a results file
    python3 run_kit.py sweep-replay [--check]                     # the window sweep (Table 6): replay of the 400 stored events
    python3 run_kit.py sweep --cases ir01 --n 0,10 --kinds near   # live window sweep (Mem0 only)
    python3 run_kit.py causal-replay [--check]                    # the paired retrieval intervention: replay of the 440 stored events (no live runner)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from wkit.adapters import BUILTIN, get_adapter  # noqa: E402
from wkit.replay import check, replay_scores  # noqa: E402
from wkit.runner import load_cases, run_events  # noqa: E402
from wkit.score import markdown, paper_table, score_results, write_csv  # noqa: E402
from wkit import causal as causalmod  # noqa: E402
from wkit import sweep as sweepmod  # noqa: E402


def reports(results: dict, base: Path) -> None:
    sc = score_results(results)
    base.with_suffix(".md").write_text(markdown(sc))
    write_csv(sc, base.with_suffix(".csv"))
    print(markdown(sc))
    print(f"reports: {base.with_suffix('.md')} and {base.with_suffix('.csv')}")


def cmd_run(a: argparse.Namespace) -> int:
    adapter = get_adapter(a.adapter)
    cases = load_cases(a.cases.split(",") if a.cases else None)

    def progress(ev: dict) -> None:
        print(f"[{ev['case']} withdraw {ev['withdrawn']}] ok={ev['ingest_ok']}" + (f" ERROR {ev['error']}" if ev["error"] else ""), flush=True)

    res = run_events(adapter, cases, a.order, tuple(a.withdrawals.split(",")), progress)
    out = Path(a.out) if a.out else HERE / "results" / f"{adapter.name}-{a.order}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1) + "\n")
    print("wrote", out)
    reports(res, out.with_suffix(""))
    return 0


def cmd_score(a: argparse.Namespace) -> int:
    path = Path(a.results)
    reports(json.loads(path.read_text()), path.with_suffix(""))
    return 0


def cmd_replay(a: argparse.Namespace) -> int:
    sc = replay_scores()
    print(paper_table(sc))
    for name, s in sc.items():
        print(f"\n{name}: {s['meta']['surface']}")
    if a.check:
        bad = 0
        for name, ok, msg in check(sc):
            print(("PASS " if ok else "FAIL ") + f"{name}: {msg}")
            bad += not ok
        return 1 if bad else 0
    return 0


def cmd_sweep_replay(a: argparse.Namespace) -> int:
    ev = sweepmod.load_events()
    print(sweepmod.markdown(ev))
    if a.check:
        bad = 0
        for name, ok_, msg in sweepmod.check(ev):
            print(("PASS " if ok_ else "FAIL ") + f"{name}: {msg}")
            bad += not ok_
        return 1 if bad else 0
    return 0


def cmd_causal_replay(a: argparse.Namespace) -> int:
    ev = causalmod.load_events()
    print(causalmod.markdown(ev))
    if a.check:
        bad = 0
        for name, ok_, msg in causalmod.check(ev):
            print(("PASS " if ok_ else "FAIL ") + f"{name}: {msg}")
            bad += not ok_
        return 1 if bad else 0
    return 0


def cmd_sweep(a: argparse.Namespace) -> int:
    extra = ["--dry-run"] if a.dry_run else []
    return sweepmod.run_live(a.cases, a.n, a.kinds, a.model, a.out, extra)


def cmd_selftest(a: argparse.Namespace) -> int:
    return subprocess.call([sys.executable, str(HERE / "selftest.py")])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run"); r.add_argument("--adapter", required=True, help=f"{sorted(BUILTIN) + ['mem0']} or package.module:ClassName")
    r.add_argument("--cases", help="comma list of case ids (default: all 40)"); r.add_argument("--order", default="A-B", choices=["A-B", "B-A"])
    r.add_argument("--withdrawals", default="A,B"); r.add_argument("--out"); r.set_defaults(fn=cmd_run)
    s = sub.add_parser("score"); s.add_argument("results"); s.set_defaults(fn=cmd_score)
    p = sub.add_parser("replay"); p.add_argument("--check", action="store_true", help="exit 1 unless the replay equals the paper's Table 3"); p.set_defaults(fn=cmd_replay)
    w = sub.add_parser("sweep-replay"); w.add_argument("--check", action="store_true", help="exit 1 unless the replay equals the paper's Table 6"); w.set_defaults(fn=cmd_sweep_replay)
    c = sub.add_parser("causal-replay"); c.add_argument("--check", action="store_true", help="exit 1 unless the replay equals the paper's intervention results"); c.set_defaults(fn=cmd_causal_replay)
    v = sub.add_parser("sweep", help="live window sweep (Mem0 only: run this with the interpreter of an environment that has mem0ai)")
    v.add_argument("--cases", help="comma list of case ids (default all 40)"); v.add_argument("--n", default="0,10,30,100"); v.add_argument("--kinds", default="near,clone,far")
    v.add_argument("--model", help="extractor model (default mistral:latest)"); v.add_argument("--out", help="output root (default results/)"); v.add_argument("--dry-run", action="store_true"); v.set_defaults(fn=cmd_sweep)
    t = sub.add_parser("selftest"); t.set_defaults(fn=cmd_selftest)
    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
