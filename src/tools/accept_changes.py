#!/usr/bin/env python3
"""Accept every pending tracked change in the paper sources: turn the revision macros into plain text.

    python3 src/tools/accept_changes.py                  # acm-sac/ next to src/; resolves in place, sets \\showchangesfalse
    python3 src/tools/accept_changes.py --dry-run        # count only
    python3 src/tools/accept_changes.py --dir /path/to/copy

Rules (the macros are defined in the preamble of 'ACM SAC template.tex'):
  \\addtext{X} -> X     \\deltext{X} -> removed     \\replace{OLD}{NEW} -> NEW     \\replmark{OLD}{NEW} -> NEW
  \\delrow{a}{b}{c}{d} -> removed     a line holding only \\addblock -> removed
Only the document body is touched (the preamble keeps the macro definitions). Rejecting changes is not supported: restore from git.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

NARGS = {"addtext": 1, "deltext": 1, "replace": 2, "replmark": 2, "delrow": 4}
PAT = re.compile(r"\\(addtext|deltext|replace|replmark|delrow)(?![A-Za-z])")


def group_end(s: str, i: int) -> int:
    depth, j = 0, i
    while j < len(s):
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    raise ValueError("unbalanced braces")


def resolve(s: str) -> str:
    out, i = [], 0
    while True:
        m = PAT.search(s, i)
        if not m:
            out.append(s[i:])
            return "".join(out)
        out.append(s[i:m.start()])
        name, j, args = m.group(1), m.end(), []
        for _ in range(NARGS[name]):
            if s[j] != "{":
                raise ValueError(f"\\{name} expects {NARGS[name]} braced arguments near: {s[j:j + 40]!r}")
            k = group_end(s, j)
            args.append(s[j + 1:k])
            j = k + 1
        if name == "addtext":
            out.append(resolve(args[0]))
        elif name in ("replace", "replmark"):
            out.append(resolve(args[1]))
        i = j


def count(s: str) -> int:
    return len(PAT.findall(s)) + len(re.findall(r"^[ \t]*\\addblock[ \t]*$", s, flags=re.M))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=str(Path(__file__).resolve().parent.parent.parent / "acm-sac"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    root = Path(a.dir)
    total = 0
    for f in sorted((root / "sections").glob("*.tex")):
        s = f.read_text()
        n = count(s)
        if n:
            total += n
            print(f"{f.relative_to(root)}: {n} item(s)")
            if not a.dry_run:
                f.write_text(re.sub(r"^[ \t]*\\addblock[ \t]*\n", "", resolve(s), flags=re.M))
    main_tex = root / "ACM SAC template.tex"
    s = main_tex.read_text()
    k = s.index("\\begin{document}")
    head, body = s[:k], s[k:]
    n = count(body)
    if n:
        total += n
        print(f"{main_tex.name} (body): {n} item(s)")
    if not a.dry_run:
        body = re.sub(r"^[ \t]*\\addblock[ \t]*\n", "", resolve(body), flags=re.M)
        head = head.replace("\\showchangestrue\n\\ifshowchanges\n", "\\showchangesfalse\n\\ifshowchanges\n", 1)
        main_tex.write_text(head + body)
    print(f"{'would accept' if a.dry_run else 'accepted'} {total} tracked change item(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
