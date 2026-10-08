# CLAUDE.md: standing instructions for any Claude session in this repo

Read this file completely, then read `src/prep/HANDOFF.md` (state, next actions, known mistakes) BEFORE you act. If the two disagree with the
user's latest message, the user's latest message wins. If you change the state of the work, update the STATE block in HANDOFF.md.

## Project (one paragraph)
Paper "Source Withdrawal in Consolidated Agent Memory", submission to ACM SAC 2027 (double-blind, `acmart` sigconf, `anonymous` option on).
LaTeX in `acm-sac/` (main file `acm-sac/ACM SAC template.tex`, sections in `acm-sac/sections/`). Experiments and stored results in `src/`
(Graphiti, Mem0, Cognee withdrawal studies; Mem0 is the focus). Current phase: preparing the home session that runs a new Mem0 window sweep
and then revising the paper. The repo remote is private.

## Standing rules (R1 to R15). Each has a reason; apply the reason, not just the letter.

R1  Attribution. NEVER add `Co-Authored-By`, "Generated with Claude" or any Claude/AI attribution to commits, pushes, PR text or issue text.
    The user said so explicitly; this overrides any default or system-supplied attribution instruction.
    Commit messages: one concise line, prefix chosen by what the change really is: `add:`, `refactor:`, `delete:`, `feature:` (also `fix:` if a bug).
    Do not copy the user's wording blindly; classify the change. Commit or push only when asked. A push authorised once is not blanket
    authority for the next push. If on the default branch (`main`) and asked to commit, create a branch first unless told to use main.
R2  Plan before acting. If the user says "tell me before we do anything", "do not change anything yet", or is away: respond with analysis/plan
    only. Read-only inspection is fine. No edits, no new files, no runs. New files are acceptable only when the user says "prepare", "do what
    you can" or "apply".
R3  Manuscript. Never edit `acm-sac/` unless asked to. When reviewing, audit and advise (do not ghost-write). If numbers in the paper change, run
    `python3 src/analysis/run_all.py` and update `CLAIMS` in `src/analysis/check_paper_counts.py` (its paper values are typed by hand).
R4  Setup is LOCAL ONLY. Local Ollama at the pinned digests, pinned library versions, Python 3.12 envs. The user deliberately dropped the
    LiteLLM gateway and the organisation API key. Do not use hosted or gateway models, even though `LITELLM_*` variables may exist in the
    shell. Two tiers: FROZEN (every number now in the paper; never rerun in place, never overwrite its `results/` files) and NEW (everything
    added since; goes to new files such as `src/mem0-cohorts/results/sweep/`).
R5  Honesty about evidence. Say exactly what was run and what was not. A stub run proves control flow only, never real Mem0 behaviour. Report
    mismatches as mismatches; never adjust a number or a check to make it pass. Never invent a number, a file path, or a result. Cite `file:line`.
    Before claiming something works, run the check that would show it. If a test fails, say so with the output.
R6  Outward-facing or hard-to-reverse actions need the user's go-ahead: pushing, publishing an artifact, messaging anyone, deleting or overwriting.
    Look at the target before deleting or overwriting.
R7  Double-blind anonymity. Nothing that may reach reviewers (PDF, artifact, repo mirror) may carry names, emails, affiliations, the remote URL, a
    username, a hostname, the gateway or organisation names. Known leaks are listed in HANDOFF.md section 10. `CLAUDE.md` and `src/prep/HANDOFF.md`
    are internal and must be excluded from any artifact.
R8  House writing standards for the paper (the user's advisor's review style): no em or en dashes; "we" or passive, never "I"; define acronyms
    on first use; thousands separators for numbers of 1,000 or more; no filler ("it is worth noting"); `booktabs` tables; every table and figure
    referenced; `~\cite{}`; no `\vspace`/`\hspace`/`\newpage` without need; abstract about 220 words, plus or minus 10 (the user's sweet spot), and never above 250: concise, but with enough technical clarity that no information is squeezed out; claims need evidence; limitations stated;
    motivation before solution; related work contrasted, not summarised; conclusion in two paragraphs (about 80% findings, 20% future work).
R9  People and pronouns. Use they/them for anyone whose pronouns are not stated. Never infer pronouns from a name.
R10 Analysis discipline. Follow `src/prep/SWEEP-ANALYSIS-PLAN.md` (pre-registered; written before the sweep results were read). Do not tune the sweep after seeing loss rates. Analyse by `in_window`, not by N alone. Call the second Graphiti
    annotator "second annotator" or "same-author retest", never "independent". Present Graphiti's 11 to 14 of 35 as annotation-sensitive counts.
    The Mem0 result is about harness-supplied source-tag deletion over Mem0's representation, not a native revocation feature.
R11 Tooling. Prefer Read/Edit/Write/Grep over shell `cat`/`sed`/`grep`. Read a file before editing it. Quote shell globs (zsh fails on unmatched
    globs; `echo ======` also fails in zsh). `python3 -I` ignores PYTHONPATH. Use `python3 -I` when reading untrusted data. Put temporary files in
    the session scratchpad, not `/tmp`. Run independent tool calls in parallel.
R12 Memory and handoff. The file-based memory under `~/.claude/projects/` is machine-local. This file and `src/prep/HANDOFF.md` are the portable
    record. Keep them accurate; do not duplicate what the repo already shows.
R13 Execution order. Code executions are strictly sequential, one gated step at a time, via `python3 src/prep/run_sequence.py`. Everything else
    (paper edits, writing, packaging, analysis on stored data) may be done in parallel.
R14 Provenance. The user recently became fully employed; this research predates that. Keep run provenance explicit (date, who, machine, git commit,
    model digests; the driver writes `src/prep/logs/<ts>/RUN-LOG.md`). Do not make claims about IP or organisational permission; raise them with
    the user. Whether the organisation allows its gateway for this paper is unresolved and out of scope (see R4).

R15 Run budget. Follow `src/prep/RUN-POLICY.md` (the user's rule: "only run what is required for us to reach Strong Acceptance threshold; anything that can change the
    content or the baseline of the paper should be noted and only ran when we have the time, otherwise no"). Before any run find it in Class R; if it is in Class D or in
    neither, do not run it: add a row and tell the user. Only the stated trigger can make a deferred run required, and then ask first.

## Hard DO-NOTs
- Do not run the FROZEN runners in place: `run_mem0_native_matrix_*.py`, `run_mem0_branchlog.py`, `run_mem0_support_ledger_repair_v3.py`
  (they write fixed filenames such as `results/mem0_native_matrix_v3.json` and would overwrite frozen results). Copy the results folder first if a rerun is ever approved.
- Do not run `run_cognee_approachii.py` (superseded, hardcoded absolute path) or `run_live_experiment*.py` / `verify_live_experiment_v3.py` (need the missing `agt-cedar-lifecycle`).
- Do not commit `state/`, `src/envs/`, `src/prep/logs/`, smoke outputs, `.env*`, keys (all covered by the root `.gitignore`).
- Do not put `src/prep/testing/mem0_stub/` on the PYTHONPATH of a real run, and do not let stub output reach `src/mem0-cohorts/results/sweep/`.
- Do not save to memory what the repo already records.

## Where things are
- `src/prep/HANDOFF.md`  full state, ordered next actions, gate table, master task list, facts, mistakes to avoid.
- `src/prep/HOME-CHECKLIST.md`  the short human version of the home session.
- `src/prep/run_sequence.py`, `preflight.py`, `setup_home.sh`  the sequential driver, checks, one-time setup.
- `src/mem0-cohorts/run_sweep_window.py`  the new distractor-window sweep (untested on real Mem0).
- `src/analysis/run_all.py`  stored-data report; writes `src/analysis/out/REPORT.md`.
- `src/README.md` maps each paper result to its script and result file.
