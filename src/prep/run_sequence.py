#!/usr/bin/env python3
"""Sequential run driver for the home session. One command, steps in order, stops at the first failed gate.

    python3 src/prep/run_sequence.py --mem0-python src/envs/mem0/bin/python            # steps 0-4, stops after the smoke gate
    python3 src/prep/run_sequence.py --mem0-python src/envs/mem0/bin/python --full     # continues into the full sweep
    python3 src/prep/run_sequence.py --dry-run                                          # print the plan only

Steps (each logged under src/prep/logs/<timestamp>/; the log directory is git-ignored):
  0 preflight          blocking   Ollama up, mistral + nomic digests pinned, mem0 env pinned
  1 stored-data report non-block  src/analysis/run_all.py (no models)
  2 mem0 source check  non-block  the hash-skip code is where the paper cites it (lines 1009 to 1024)
  3 sweep smoke test   blocking   1 case, N in {0, 30}, kinds near/clone/far (4 events), tag "smoke"
  4 smoke gate         blocking   Mem0's retrieval was captured; near/clone/far behave as designed
  5 full sweep         --full     400 events, resumable, local mistral:latest, then the summary
Only local Ollama is used. Existing frozen runners are never invoked. Everything the sweep writes goes to
results/sweep/ and state/ (SWEEP_ROOT overrides the base directory).
"""
from __future__ import annotations

import argparse
import datetime as dt
import getpass
import json
import os
import platform
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PREP = Path(__file__).resolve().parent
SRC = PREP.parent
SWEEP = SRC / "mem0-cohorts" / "run_sweep_window.py"
BASE = Path(os.getenv("SWEEP_ROOT", str(SRC / "mem0-cohorts")))
RES = BASE / "results" / "sweep"
FULL_EVENTS = 400
SMOKE = {"SWEEP_TAG": "smoke", "SWEEP_CASES": "ir01", "SWEEP_N": "0,30", "SWEEP_KINDS": "near,clone,far"}
SMOKE_EVENTS = 4

STAMP = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
LOGDIR = PREP / "logs" / STAMP
journal: list[dict] = []


def say(msg: str) -> None:
    print(msg, flush=True)


def run_step(name: str, cmd: list[str], env: dict | None = None) -> tuple[int, float, list[str]]:
    """Run a command, tee its output to the console and to a log file, return (rc, seconds, lines)."""
    LOGDIR.mkdir(parents=True, exist_ok=True)
    log = LOGDIR / f"{name}.log"
    say(f"\n=== {name}: {' '.join(cmd)}")
    t0 = time.time()
    lines: list[str] = []
    with open(log, "w") as f, subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env) as p:
        for line in p.stdout:  # type: ignore[union-attr]
            print(line, end="", flush=True); f.write(line); lines.append(line)
        rc = p.wait()
    secs = time.time() - t0
    say(f"--- {name}: exit {rc} in {secs:.0f}s (log: {log.relative_to(SRC.parent)})")
    return rc, secs, lines


def note(step: str, status: str, detail: str = "", seconds: float = 0.0) -> None:
    journal.append({"step": step, "status": status, "detail": detail, "seconds": round(seconds, 1)})


def environment_lines(mem0_py: str) -> list[str]:
    """Machine, Ollama and env facts that decide whether two runs are comparable. Best effort; '?' when unknown."""
    def sh(*a: str) -> str:
        try:
            return subprocess.run(a, capture_output=True, text=True, timeout=20).stdout.strip() or "?"
        except Exception:  # noqa: BLE001
            return "?"
    ver_code = "import importlib.metadata as m; print(m.version('mem0ai'))"
    chip = sh("sysctl", "-n", "machdep.cpu.brand_string")
    if chip == "?":
        chip = platform.processor() or platform.machine() or "?"
    mem = sh("sysctl", "-n", "hw.memsize")
    ram = f"{int(mem) / 2 ** 30:.0f} GB RAM" if mem.isdigit() else "RAM ?"
    try:
        with urllib.request.urlopen("http://localhost:11434/api/version", timeout=3) as r:
            ollama_ver = json.load(r).get("version", "?")
    except Exception:  # noqa: BLE001
        ollama_ver = "? (server not reachable)"
    plist_settings: dict[str, str] = {}
    try:  # settings the brew service passes to Ollama (they change generation, e.g. a quantised KV cache)
        import plistlib
        plist = Path.home() / "Library" / "LaunchAgents" / "sh.brew.ollama.plist"
        if plist.exists():
            plist_settings = {k: str(v) for k, v in plistlib.loads(plist.read_bytes()).get("EnvironmentVariables", {}).items() if k.startswith("OLLAMA_")}
    except Exception:  # noqa: BLE001
        plist_settings = {"plist": "unreadable"}
    svc = sh("brew", "services", "list")
    started = any(l.split()[0] == "ollama" and "started" in l for l in svc.splitlines() if l.strip())
    shell_settings = {k: v for k, v in os.environ.items() if k.startswith("OLLAMA_")}
    return [
        f"- machine: {chip}, {ram}, {platform.platform()}",
        f"- Ollama server version: {ollama_ver}",
        f"- Ollama brew-service plist settings: {json.dumps(plist_settings) if plist_settings else 'none'}; brew service is "
        + ("RUNNING, so these apply to the server" if started else "not running, so these do NOT apply unless the server was started that way"),
        f"- OLLAMA_* in the shell that launched this driver: {json.dumps(shell_settings) if shell_settings else 'none'} "
        "(settings of a server started elsewhere cannot be read from here)",
        f"- mem0 env: python {sh(mem0_py, '-c', 'import sys; print(sys.version.split()[0])')}, "
        f"mem0ai {sh(mem0_py, '-c', ver_code)}",
        f"- driver python: {platform.python_version()}",
    ]


def write_run_log(args: argparse.Namespace, exit_code: int) -> None:
    def sh(*a: str) -> str:
        try:
            return subprocess.run(a, capture_output=True, text=True, timeout=20).stdout.strip()
        except Exception:  # noqa: BLE001
            return "?"
    digests = {}
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3) as r:
            digests = {m["name"]: m["digest"][:12] for m in json.load(r).get("models", [])}
    except Exception:  # noqa: BLE001
        pass
    md = [f"# Run log {STAMP}", "",
          f"- ran by: {getpass.getuser()} on {platform.node()} ({platform.platform()})",
          f"- git: {sh('git', '-C', str(SRC), 'rev-parse', '--short', 'HEAD')}"
          + (", uncommitted changes present" if sh("git", "-C", str(SRC), "status", "--porcelain", "--", ".") else ", clean"),
          f"- endpoint: local Ollama only; digests: {json.dumps(digests)}",
          *environment_lines(args.mem0_python),
          f"- args: {' '.join(sys.argv[1:])}", f"- exit code: {exit_code}", "",
          "| step | status | seconds | detail |", "|---|---|---|---|"]
    md += [f"| {j['step']} | {j['status']} | {j['seconds']} | {j['detail']} |" for j in journal]
    md += ["", "This file contains a username and hostname. It is git-ignored; do not ship it in the anonymised artifact.", ""]
    LOGDIR.mkdir(parents=True, exist_ok=True)
    (LOGDIR / "RUN-LOG.md").write_text("\n".join(md))
    say(f"\nrun log: {(LOGDIR / 'RUN-LOG.md').relative_to(SRC.parent)}")


def mem0_source_check(mem0_py: str) -> tuple[str, str]:
    code = ("import mem0, pathlib, sys; p = pathlib.Path(mem0.__file__).parent / 'memory' / 'main.py'; "
            "print(p if p.exists() else 'MISSING')")
    out = subprocess.run([mem0_py, "-c", code], capture_output=True, text=True).stdout.strip().splitlines()
    path = out[-1] if out else "MISSING"
    if path == "MISSING":
        return "WARN", "mem0/memory/main.py not found in the env; cannot confirm the paper's cited lines"
    hits = [i + 1 for i, l in enumerate(Path(path).read_text().splitlines()) if "Skipping duplicate memory" in l or "hash match" in l.lower()]
    if not hits:
        return "WARN", "no hash-skip log line found in memory/main.py; the paper's mechanism text may not match this version"
    ok = any(1009 <= h <= 1024 for h in hits)
    return ("PASS" if ok else "WARN"), f"hash-skip text at line(s) {hits}; paper cites 1009 to 1024"


def smoke_gate(lines: list[str]) -> tuple[str, list[str], list[str]]:
    """Return (verdict, problems, notes). verdict: FAIL, STOP (nothing leaves the window) or OK."""
    problems: list[str] = []; notes: list[str] = []
    files = [p for p in sorted(RES.glob("smoke-*.json")) if not p.name.startswith("summary-")]
    if len(files) != SMOKE_EVENTS:
        problems.append(f"expected {SMOKE_EVENTS} smoke events on disk, found {len(files)}")
    if any(" ERROR " in l for l in lines):
        problems.append("the sweep printed ERROR lines: " + "; ".join(l.strip() for l in lines if " ERROR " in l)[:300])
    pushed_out = False
    for p in files:
        d = json.loads(p.read_text())
        label = f"{d['kind']} n={d['n_distractors']}"
        if d["in_window_source"] != "captured":
            problems.append(f"{label}: Mem0's retrieval was not captured (in_window_source={d['in_window_source']}); the vector-store wrapper did not attach")
        elif not d["retrieval_calls"] or all(c["n_results"] == 0 for c in d["retrieval_calls"]):
            problems.append(f"{label}: capture attached but saw no results")
        if not d["eligible"]:
            notes.append(f"{label}: not eligible (an identifier was missing before withdrawal: {d['pre']})")
        notes.append(f"{label}: in_window={d['in_window']} branch={d['branch']} loss={d['loss']} limit/results={[(c['limit'], c['n_results']) for c in d['retrieval_calls']]}")
        if d["kind"] in ("near", "clone") and d["n_distractors"] > 0 and not d["in_window"]:
            pushed_out = True
    if problems:
        return "FAIL", problems, notes
    if not pushed_out:
        notes.append("neither near nor clone pushed A's record out of Mem0's retrieval at N=30")
        return "STOP", problems, notes
    return "OK", problems, notes


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mem0-python", default=str(SRC / "envs" / "mem0" / "bin" / "python"), help="interpreter of the mem0 env")
    ap.add_argument("--full", action="store_true", help="continue into the full 400-event sweep after the smoke gate")
    ap.add_argument("--full-anyway", action="store_true", help="run the full sweep even if the smoke test shows nothing leaves the window")
    ap.add_argument("--max-hours", type=float, default=8.0, help="refuse the full sweep if the estimate exceeds this (use --force to override)")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--allow-digest-drift", action="store_true", help="accept a changed digest on mistral/nomic (recorded in the run log)")
    ap.add_argument("--skip-preflight", action="store_true", help="testing only: skip step 0")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    plan = [("0 preflight", "blocking"), ("1 stored-data report", "non-blocking"), ("2 mem0 source check", "non-blocking"),
            ("3 sweep smoke test", "blocking"), ("4 smoke gate", "blocking"), ("5 full sweep", "only with --full")]
    if a.dry_run:
        for s, k in plan:
            say(f"{s:24} {k}")
        say(f"\nsmoke env: {SMOKE}\nfull sweep: {FULL_EVENTS} events, defaults, local mistral:latest\noutputs: {RES}")
        return 0

    code = 1
    try:
        code = _run(a)
    finally:
        write_run_log(a, code)
    return code


def _run(a: argparse.Namespace) -> int:
    py = a.mem0_python
    # 0 preflight
    if a.skip_preflight:
        note("0 preflight", "SKIPPED", "--skip-preflight (testing only)")
    else:
        cmd = [sys.executable, str(PREP / "preflight.py"), "--only", "mem0", "--models", "mistral:latest,nomic-embed-text:latest", "--mem0-python", py]
        if a.allow_digest_drift:
            cmd.append("--allow-digest-drift")
        rc, secs, _ = run_step("0-preflight", cmd)
        note("0 preflight", "PASS" if rc == 0 else "FAIL", "", secs)
        if rc != 0:
            say("\nSTOP: preflight failed. Fix the FAIL lines above (see src/prep/HOME-CHECKLIST.md) and rerun.")
            return 1
    # 1 stored-data report
    rc, secs, lines = run_step("1-analysis", [sys.executable, str(SRC / "analysis" / "run_all.py")])
    tally = next((l.strip() for l in lines if l.startswith("PASS:")), "")
    note("1 stored-data report", "OK" if rc == 0 else "ATTENTION", tally, secs)
    if rc != 0:
        say("NOTE: a paper count did not match the stored results (see src/analysis/out/REPORT.md). Continuing; resolve before submission.")
    # 2 mem0 source check
    lvl, detail = mem0_source_check(py)
    say(f"\n=== 2-mem0-source-check: {lvl}: {detail}")
    note("2 mem0 source check", lvl, detail)
    # 3 smoke test
    env = {**os.environ, **SMOKE}
    for stale in ("SWEEP_MODEL",):
        env.pop(stale, None)
    rc, secs_smoke, lines = run_step("3-smoke", [py, str(SWEEP)], env)
    note("3 sweep smoke test", "PASS" if rc == 0 else "FAIL", f"{SMOKE_EVENTS} events", secs_smoke)
    if rc != 0:
        say("\nSTOP: the smoke test crashed. Read src/prep/logs/*/3-smoke.log; likely a Mem0 API difference (infer=False, get_all top_k).")
        return 2
    # 4 smoke gate
    verdict, problems, notes = smoke_gate(lines)
    say("\n=== 4-smoke-gate")
    for n in notes:
        say("  " + n)
    for p in problems:
        say("  PROBLEM: " + p)
    note("4 smoke gate", verdict, "; ".join(problems) or "; ".join(notes)[:300])
    if verdict == "FAIL":
        say("\nSTOP: gate failed. Fix the wrapper or script, delete results/sweep/smoke-*.json, rerun.")
        return 3
    if verdict == "STOP" and not a.full_anyway:
        say("\nSTOP: the distractors did not push A's record out of Mem0's retrieval at N=30. A full sweep would probably show "
            "in_window=True everywhere. That is itself a result (the duplicate is the nearest neighbour). Send me the smoke output; "
            "rerun with --full-anyway to spend the hours regardless.")
        return 4
    if not a.full:
        say("\nGate passed. Rerun with --full to start the full sweep (resumable).")
        return 0
    # 5 full sweep
    per_event = secs_smoke / SMOKE_EVENTS
    if per_event < 10:  # the smoke events were already on disk, so this timing says nothing about real events
        per_event = 60.0
        say("\nsmoke events were cached; using a conservative 60 s per event for the estimate")
    est = per_event * FULL_EVENTS
    say(f"\nestimate for {FULL_EVENTS} events: {est / 3600:.1f} h (from the smoke run; distractor inserts add a little)")
    if est > a.max_hours * 3600 and not a.force:
        say(f"STOP: estimate exceeds --max-hours {a.max_hours}. Rerun with --force, or reduce scope with SWEEP_N / SWEEP_KINDS / SWEEP_CASES.")
        note("5 full sweep", "REFUSED", f"estimate {est / 3600:.1f} h")
        return 5
    env = {k: v for k, v in os.environ.items() if not k.startswith("SWEEP_") or k == "SWEEP_ROOT"}
    rc, secs, lines = run_step("5-full-sweep", [py, str(SWEEP)], env)
    errors = [l for l in lines if " ERROR " in l]
    note("5 full sweep", "PASS" if rc == 0 and not errors else "ATTENTION", f"{len(errors)} ERROR lines", secs)
    run_step("5b-summary", [py, str(SWEEP), "--summary-only"], env)
    if errors:
        say(f"\nNOTE: {len(errors)} events errored; rerun the same command to retry them (finished events are skipped).")
    say("\nDone. Read results/sweep/summary-mistral-latest.json and send me the table. Analyse by in_window, not by N.")
    return 0



if __name__ == "__main__":
    sys.exit(main())
