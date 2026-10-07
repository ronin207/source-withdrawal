#!/usr/bin/env python3
"""Preflight check before running the withdrawal experiments. Stdlib only; changes nothing.

Reports PASS/WARN/FAIL for: interpreter, Ollama and the four pinned model digests, the three
per-system environments (pinned library versions), and git state. Local setup only, as in the paper runs.

    python3 src/prep/preflight.py
    python3 src/prep/preflight.py --only mem0 --models mistral:latest,nomic-embed-text:latest   # what the sweep needs
    python3 src/prep/preflight.py --mem0-python /path/to/envs/mem0/bin/python ...
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent

# Digest prefixes from src/README.md. These are the frozen local models behind every paper number.
OLLAMA_PINNED = {
    "llama3.1:8b": "46e0c10c",
    "gemma3:12b": "f4031aab",
    "mistral:latest": "6577803a",
    "nomic-embed-text:latest": "0a109f42",
}
# Pinned library versions (src/README.md, paper Table 2).
PINNED_PKGS = {"mem0": ("mem0ai", "2.0.18"), "graphiti": ("graphiti-core", "0.29.3"), "cognee": ("cognee", "1.5.2")}

results: list[tuple[str, str, str]] = []


def rec(level: str, name: str, detail: str = "") -> None:
    results.append((level, name, detail))
    print(f"[{level:4}] {name}" + (f": {detail}" if detail else ""))


def check_python() -> None:
    v = sys.version_info
    # README: environments were built on Python 3.12.13. This interpreter only drives checks.
    rec("PASS" if (v.major, v.minor) == (3, 12) else "WARN", "interpreter",
        f"{v.major}.{v.minor}.{v.micro} (system runs were on 3.12.13; per-system envs must be 3.12)")


def check_ollama(models: list[str], drift_ok: bool) -> None:
    try:
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=3) as r:
            tags = json.load(r)
    except Exception as e:  # noqa: BLE001
        rec("FAIL", "ollama", f"not reachable at localhost:11434 ({type(e).__name__}); start it and pull the pinned models")
        return
    have = {m["name"]: m["digest"] for m in tags.get("models", [])}
    for name, prefix in OLLAMA_PINNED.items():
        needed = name in models
        digest = have.get(name)
        if digest is None:
            rec("FAIL" if needed else "WARN", f"ollama model {name}", "missing" + ("" if needed else " (not needed for the selected steps)"))
        elif digest.startswith(prefix):
            rec("PASS", f"ollama model {name}", f"digest {prefix} matches")
        else:
            lvl = "FAIL" if (needed and not drift_ok) else "WARN"
            rec(lvl, f"ollama model {name}", f"digest {digest[:8]} != pinned {prefix}; results would not be comparable"
                + (" (allowed by --allow-digest-drift; the actual digest goes in the run log)" if drift_ok and needed else ""))


def check_envs(overrides: dict[str, str | None], only: list[str]) -> None:
    for key, (pkg, want) in PINNED_PKGS.items():
        if only and key not in only:
            continue
        cands = [overrides.get(key), SRC / "envs" / key / "bin" / "python", SRC.parent / "envs" / key / "bin" / "python"]
        py = next((str(c) for c in cands if c and Path(str(c)).exists()), None)
        if py is None:
            rec("FAIL", f"env {key}", f"no interpreter found (pass --{key}-python); requirements/{key}.txt")
            continue
        try:
            out = subprocess.run([py, "-c", f"import importlib.metadata as m;print(m.version('{pkg}'))"],
                                 capture_output=True, text=True, timeout=60)
            got = out.stdout.strip()
        except Exception as e:  # noqa: BLE001
            got = ""
            rec("FAIL", f"env {key}", f"{type(e).__name__}")
            continue
        if got == want:
            rec("PASS", f"env {key}", f"{pkg} {got}")
        else:
            rec("FAIL", f"env {key}", f"{pkg} {got or 'not importable'} != pinned {want}")


def check_git() -> None:
    if not shutil.which("git"):
        rec("WARN", "git", "not installed")
        return
    def git(*a: str) -> str:
        return subprocess.run(["git", "-C", str(SRC), *a], capture_output=True, text=True).stdout.strip()
    head = git("rev-parse", "--short", "HEAD")
    dirty = git("status", "--porcelain", "--", ".")
    rec("PASS" if not dirty else "WARN", "git (src/)", f"HEAD {head}; " + ("clean" if not dirty else "uncommitted changes: record the commit and diff with every run"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for k in PINNED_PKGS:
        ap.add_argument(f"--{k}-python", dest=k, default=None, help=f"interpreter of the {k} env")
    ap.add_argument("--only", default="", help="comma list of envs to check (default: all three)")
    ap.add_argument("--models", default=",".join(OLLAMA_PINNED), help="comma list of Ollama models that must be present and pinned (others only warn)")
    ap.add_argument("--allow-digest-drift", action="store_true", help="downgrade a digest mismatch on a needed model to WARN")
    a = ap.parse_args()
    only = [x for x in a.only.split(",") if x]
    models = [x for x in a.models.split(",") if x]
    check_python(); check_ollama(models, a.allow_digest_drift); check_envs({k: getattr(a, k) for k in PINNED_PKGS}, only); check_git()
    n = {lv: sum(1 for r in results if r[0] == lv) for lv in ("PASS", "WARN", "FAIL")}
    print(f"\n{n['PASS']} pass, {n['WARN']} warn, {n['FAIL']} fail")
    return 1 if n["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
