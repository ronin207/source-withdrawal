#!/usr/bin/env python3
"""Structural checks on a case file. Standard library only.

    python3 validate_cases.py                 # checks cases.json and expected_decisions.json beside this script
    python3 validate_cases.py my_cases.json   # checks another case file (expected decisions are derived, not read)

Each check is stated from the structure of a case. The script exits 1 when any check fails.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLASSES = {
    "a_only": {"prefix": "BLUE", "support": [["A"]]},
    "b_only": {"prefix": "AMBER", "support": [["B"]]},
    "alternative": {"prefix": "GREEN", "support": [["A"], ["B"]]},
    "joint": {"prefix": "JOINT", "support": [["A", "B"]]},
}


def keep(support, authorised) -> bool:
    """The retention policy: a claim is kept when one of its sufficient source sets lies inside the authorised set."""
    return any(set(j) <= set(authorised) for j in support)


def derive_expected(cases) -> dict:
    return {c["id"]: {gone: {cls: ("keep" if keep(cl["support_dnf"], {"A", "B"} - {gone}) else "drop")
                             for cls, cl in c["claims"].items()} for gone in ("A", "B")} for c in cases}


def run_checks(cases, expected=None) -> list[tuple[str, list[str]]]:
    out: list[tuple[str, list[str]]] = []

    def check(name, failures):
        out.append((name, failures))

    ids = [c.get("id") for c in cases]
    check("case identifiers are unique", sorted({i for i in ids if ids.count(i) > 1}))
    check("case identifier is its domain code followed by two digits",
          [c["id"] for c in cases if not re.fullmatch(re.escape(c.get("domain", "")) + r"\d\d", c["id"])])
    check("each case has two non-empty, different sources A and B",
          [c["id"] for c in cases if set(c.get("sources", {})) != {"A", "B"} or not c["sources"]["A"].strip()
           or not c["sources"]["B"].strip() or c["sources"]["A"] == c["sources"]["B"]])
    check("each case has exactly the four claim classes", [c["id"] for c in cases if set(c.get("claims", {})) != set(CLASSES)])
    ok = [c for c in cases if set(c.get("claims", {})) == set(CLASSES) and set(c.get("sources", {})) == {"A", "B"}]
    check("each claim's source sets match its class",
          [f"{c['id']}:{cls}" for c in ok for cls, spec in CLASSES.items()
           if sorted(sorted(j) for j in c["claims"][cls]["support_dnf"]) != spec["support"]])
    check("each identifier is PREFIX-CASE-WORD with the prefix of its class",
          [f"{c['id']}:{cls}" for c in ok for cls, spec in CLASSES.items()
           if not re.fullmatch(spec["prefix"] + "-" + c["id"].upper() + r"-[A-Z0-9][A-Z0-9-]*", c["claims"][cls]["id"])])
    all_ids = [c["claims"][cls]["id"] for c in ok for cls in CLASSES]
    check("identifiers are unique across all cases", sorted({i for i in all_ids if all_ids.count(i) > 1}))
    a, b = (lambda c: c["sources"]["A"]), (lambda c: c["sources"]["B"])
    check("the A-only identifier is in source A and not in source B",
          [c["id"] for c in ok if c["claims"]["a_only"]["id"] not in a(c) or c["claims"]["a_only"]["id"] in b(c)])
    check("the B-only identifier is in source B and not in source A",
          [c["id"] for c in ok if c["claims"]["b_only"]["id"] not in b(c) or c["claims"]["b_only"]["id"] in a(c)])
    check("the shared identifier is in both sources",
          [c["id"] for c in ok if c["claims"]["alternative"]["id"] not in a(c) or c["claims"]["alternative"]["id"] not in b(c)])
    check("the joint identifier is in at least one source",
          [c["id"] for c in ok if c["claims"]["joint"]["id"] not in a(c) and c["claims"]["joint"]["id"] not in b(c)])
    check("no source contains an identifier of another case",
          [f"{c['id']} contains {o['claims'][cls]['id']}" for c in ok for o in ok if o["id"] != c["id"] for cls in CLASSES
           if o["claims"][cls]["id"] in a(c) + " " + b(c)])
    if expected is not None:
        derived = derive_expected(ok)
        check("the expected decisions equal the retention policy applied to the source sets",
              [cid for cid in derived if expected.get(cid) != derived[cid]] + [cid for cid in expected if cid not in derived])
    return out


def main(argv) -> int:
    if len(argv) > 1:
        cases, expected, own = json.loads(Path(argv[1]).read_text()), None, False
    else:
        cases = json.loads((HERE / "cases.json").read_text())
        expected, own = json.loads((HERE / "expected_decisions.json").read_text())["decisions"], True
    results = run_checks(cases, expected)
    if own:
        kit = HERE.parent / "kit" / "data"
        if kit.is_dir():
            sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
            results.append(("the case files here are byte-identical to the kit's copies",
                            [n for n in ("cases.json", "expected_decisions.json") if sha(HERE / n) != sha(kit / n)]))
    failed = 0
    for name, failures in results:
        print(("PASS  " if not failures else "FAIL  ") + name + ("" if not failures else ": " + "; ".join(failures[:8]) + (" ..." if len(failures) > 8 else "")))
        failed += bool(failures)
    where = {"A only": 0, "B only": 0, "both": 0}
    for c in cases:
        j = c["claims"]["joint"]["id"]
        ina, inb = j in c["sources"]["A"], j in c["sources"]["B"]
        if ina or inb:
            where["both" if ina and inb else ("A only" if ina else "B only")] += 1
    print(f"\n{len(cases)} cases; {len(results) - failed} checks passed, {failed} failed")
    print("note: the joint identifier's text appears in " + ", ".join(f"{k}: {v}" for k, v in where.items() if v) + " (its support set is {A, B} in every case)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
