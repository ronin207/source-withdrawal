#!/usr/bin/env python3
"""Recompute the paper's counts from the stored result files and compare.

Each check has: an id, where the paper states it, the paper's value, and a function that recomputes it
from files under src/. Status is PASS (equal), MISMATCH (recomputed differently), NOT-COMPUTABLE (the
repo has no file from which to recompute it), or ERROR (a result file did not have the expected shape).
Values in the paper columns were typed from acm-sac/sections/*.tex; if the paper changes, edit CLAIMS.

    python3 src/analysis/check_paper_counts.py          # prints a table, writes out/paper_counts.json
"""
from __future__ import annotations

import json
import re
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analysis_lib import CC, MC, OUT, RES_C, RES_M, RES_R, load, pct, wilson  # noqa: E402

NC = "NOT-COMPUTABLE"
CLAIMS: list[dict] = []


def claim(cid: str, where: str, text: str, expected, fn=None, note: str = "") -> None:
    CLAIMS.append({"id": cid, "where": where, "text": text, "expected": expected, "fn": fn, "note": note})


def per_rev(fname: str, direction: str) -> dict:
    return load(RES_C / fname)["summary"]["per_revocation"][direction]


def kn(fname: str, direction: str, cls: str, field: str) -> tuple[int, int]:
    d = per_rev(fname, direction)[cls]
    return (d[field], d["n"])


# ---- Table screening (Section 4.1, Table 3) ------------------------------------------------------
SYSTEMS = {
    "Graphiti": ("zep_approachii_result-llama318b.json", {"blue_A": (15, 20), "amber_B": (12, 20), "green_A": (0, 20), "green_B": (0, 20), "joint_A": (14, 20)}),
    "Mem0": ("mem0_approachii_result-llama318b.json", {"blue_A": (2, 38), "amber_B": (0, 38), "green_A": (5, 38), "green_B": (0, 38), "joint_A": (0, 38)}),
    "Cognee": ("cognee_approachii_fresh_result-llama318b.json", {"blue_A": (0, 39), "amber_B": (0, 39), "green_A": (0, 39), "green_B": (0, 39), "joint_A": (1, 39)}),
}
for sysname, (fname, exp) in SYSTEMS.items():
    claim(f"T3-{sysname}-elig", "Table 3 / 03-method", f"{sysname} eligible events",
          {"Graphiti": 40, "Mem0": 76, "Cognee": 78}[sysname],
          lambda f=fname: load(RES_C / f)["summary"]["n_events_valid"])
    claim(f"T3-{sysname}-blueA", "Table 3", f"{sysname} exclusive marker remains, del. A", exp["blue_A"],
          lambda f=fname: kn(f, "revoke_A", "blue", "leak"))
    claim(f"T3-{sysname}-amberB", "Table 3", f"{sysname} exclusive marker remains, del. B", exp["amber_B"],
          lambda f=fname: kn(f, "revoke_B", "amber", "leak"))
    claim(f"T3-{sysname}-greenA", "Table 3", f"{sysname} shared marker lost, del. A", exp["green_A"],
          lambda f=fname: kn(f, "revoke_A", "green", "over_redaction"))
    claim(f"T3-{sysname}-greenB", "Table 3", f"{sysname} shared marker lost, del. B", exp["green_B"],
          lambda f=fname: kn(f, "revoke_B", "green", "over_redaction"))
    claim(f"J-{sysname}", "04 Joint support", f"{sysname} joint identifier remains after withdrawing A", exp["joint_A"],
          lambda f=fname: kn(f, "revoke_A", "joint", "leak"))


def identical_sentence_cases() -> set[str]:
    out = set()
    for c in load(CC / "corpus-v3.json"):
        sents = []
        for src in (c["source_a"], c["source_b"]):
            hit = [s for s in re.split(r"(?<=\.)\s+", src) if c["green"] in s]
            sents.append(hit[0] if hit else None)
        if sents[0] is not None and sents[0] == sents[1]:
            out.add(c["id"])
    return out


claim("CORP-ident", "03-method Corpus", "shared sentence byte-identical in common corpus (cases)", 4,
      lambda: len(identical_sentence_cases()))


def mem0_common_losses_in_identical() -> tuple[int, int]:
    ev = load(RES_C / "mem0_approachii_result-llama318b.json")["events"]
    lost = {e["case"] for e in ev if e.get("revocation") == "revoke_A" and e.get("ingest_ok")
            and all(e["before_present"][c] for c in ("blue", "amber", "green"))
            and e.get("verdict", {}).get("green") == "over_redaction"}
    return (len(lost & identical_sentence_cases()), len(lost))


claim("M0-5lost-3ident", "04 RQ1 loss", "of Mem0's five common-run losses, three are byte-identical cases", (3, 5), mem0_common_losses_in_identical)


def graphiti_edge_gap(direction: str) -> tuple[int, int]:
    ev = [e for e in load(RES_C / "zep_approachii_result-llama318b.json")["events"]
          if e["revocation"] == direction and e.get("ingest_ok") and all(e["before_present"][c] for c in ("blue", "amber", "green"))]
    gap = sum(1 for e in ev if e["after"]["green"]["edges"] == 0 and e["after"]["green"]["nodes"] > 0)
    return (gap, len(ev))


claim("G-edge-A", "04 sec:graphiti", "no edge carries the shared id although node survives, revoke A", (5, 20), lambda: graphiti_edge_gap("revoke_A"))
claim("G-edge-B", "04 sec:graphiti", "same, revoke B", (1, 20), lambda: graphiti_edge_gap("revoke_B"))

# ---- Mem0 order cohort and controls (Section 4.1 loss, 4.2.2, Table 5) -------------------------------
def mm() -> dict:
    return load(RES_M / "mem0_native_matrix_v3.json")


def refs(rec: dict) -> set[str]:
    r = rec["green_source_refs_before"]
    return set(r.keys()) if isinstance(r, dict) else {str(x) for x in r}


claim("O-AB", "04 order cohort", "A withdrawn, A first: shared claim lost", (28, 40),
      lambda: (mm()["events_by_order"]["A-B"]["green_false_block"], mm()["events_by_order"]["A-B"]["valid"]))
claim("O-BA", "04 order cohort", "A withdrawn, A second: shared claim lost", (0, 40),
      lambda: (mm()["events_by_order"]["B-A"]["green_false_block"], mm()["events_by_order"]["B-A"]["valid"]))
claim("O-blue", "04 order cohort", "exclusive identifier absent after withdrawal, all events", (80, 80),
      lambda: (sum(1 for r in mm()["event_records"] if not r["blue_post_retrievable"]), len(mm()["event_records"])))
claim("O-rebuild", "04 order cohort", "rebuild from B keeps shared and B-only claims", (80, 80),
      lambda: (sum(1 for r in mm()["event_records"] if r["green_rebuild_retrievable"] and r["amber_rebuild_retrievable"]), len(mm()["event_records"])))
claim("O-rebuildAB", "Table 5", "rebuild from B kept shared claim, A-first events", (40, 40),
      lambda: (sum(1 for r in mm()["event_records"] if r["order"] == "A-B" and r["green_rebuild_retrievable"]),
               sum(1 for r in mm()["event_records"] if r["order"] == "A-B")))


def single_tag_losses() -> tuple[int, int]:
    ab = [r for r in mm()["event_records"] if r["order"] == "A-B"]
    lost = [r for r in ab if not r["green_post_retrievable"]]
    return (sum(1 for r in lost if r["green_record_count_before"] == 1 and refs(r) == {"source-A"}), len(lost))


claim("O-single", "04 sec:mem0", "all 28 losses: one shared record tagged source-A only", (28, 28), single_tag_losses)


def coincidence() -> tuple[int, int]:
    ab = [r for r in mm()["event_records"] if r["order"] == "A-B"]
    ok = sum(1 for r in ab if (r["green_record_count_before"] == 1 and refs(r) == {"source-A"}) == (not r["green_post_retrievable"]))
    return (ok, len(ab))


claim("O-coincide", "04 sec:mem0", "loss coincides with that condition in all 40 A-first events", (40, 40), coincidence)
claim("F-filter", "Table 5", "filtering and deletion produce same outcomes", (80, 80),
      lambda: (load(RES_M / "mem0_filter_transition_v3.json")["summary"]["events"] - load(RES_M / "mem0_filter_transition_v3.json")["summary"]["transition_mismatches"],
               load(RES_M / "mem0_filter_transition_v3.json")["summary"]["events"]))

FIRST = {"mem0_native_matrix_3src.json": ("A", ("A-B-C", "A-C-B")), "mem0_native_matrix_3src_wb.json": ("B", ("B-A-C", "B-C-A")),
         "mem0_native_matrix_3src_wc.json": ("C", ("C-A-B", "C-B-A"))}


def three_first(fname: str) -> tuple[int, int]:
    bo = load(RES_M / fname)["by_order"]
    return (sum(bo[o]["green_lost"] for o in FIRST[fname][1]), sum(bo[o]["n"] for o in FIRST[fname][1]))


def three_later() -> tuple[int, int]:
    lost = n = 0
    for f, (_, first) in FIRST.items():
        for o, v in load(RES_M / f)["by_order"].items():
            if o not in first:
                lost += v["green_lost"]; n += v["n"]
    return (lost, n)


for f, exp in zip(FIRST, [(25, 38), (13, 40), (4, 40)]):
    claim(f"3S-first-{FIRST[f][0]}", "Table 5", f"three-source: first-arriving {FIRST[f][0]} withdrawn, shared claim lost", exp, lambda f=f: three_first(f))
claim("3S-later", "Table 5", "three-source: later-arriving source withdrawn, shared claim lost", (0, 236), three_later)
claim("3S-rebuild", "Table 5", "three-source: rebuild from remaining two kept shared claim", (354, 354),
      lambda: (sum(1 for f in FIRST for r in load(RES_M / f)["event_records"] if r["valid"] and r["rebuild_green"]),
               sum(1 for f in FIRST for r in load(RES_M / f)["event_records"] if r["valid"])))


def t2() -> dict:
    return load(RES_M / "t2_mem0_native_matrix_3src_wb.json")["teal_by_precedence"]


def t2_pair(first: bool) -> tuple[int, int]:
    items = [(k, v) for k, v in t2().items()]
    pick = [v for k, v in items if ("precedes" in k) == first and ("follow" not in k or not first)]
    v = pick[0]
    return (v["teal_lost"], v["n"])


claim("T2-first", "Table 5", "two-of-three: B preceded C, claim lost", (27, 59), lambda: t2_pair(True))
claim("T2-later", "Table 5", "two-of-three: B followed C, claim lost", (0, 59), lambda: t2_pair(False))
claim("P-loss", "Table 5", "paraphrase: first-writer loss, A first", (1, 40),
      lambda: (load(RES_M / "mem0_native_matrix_para.json")["A-B"]["green_lost"], load(RES_M / "mem0_native_matrix_para.json")["A-B"]["n"]))
claim("P-residue", "04 sec:mem0", "paraphrase: A's label remains, A first", (5, 40),
      lambda: (load(RES_M / "mem0_native_matrix_para.json")["A-B"]["blue_residual"], load(RES_M / "mem0_native_matrix_para.json")["A-B"]["n"]))
claim("L-total", "Table 5", "logged ingestion: shared claim lost", (34, 40),
      lambda: (load(RES_M / "mem0_branchlog_summary.json")["losses"], load(RES_M / "mem0_branchlog_summary.json")["events"]))
claim("L-omit", "Table 5", "logged ingestion: extractor omitted (losses)", 20,
      lambda: load(RES_M / "mem0_branchlog_summary.json")["losses_by_branch"]["extractor_omitted"])
claim("L-hash", "Table 5", "logged ingestion: hash check skipped (losses)", 14,
      lambda: load(RES_M / "mem0_branchlog_summary.json")["losses_by_branch"]["hash_skip"])


def pooled() -> dict:
    t3 = [load(RES_M / f) for f in FIRST]
    valid = mm()["valid_events"] + sum(d["valid_events"] for d in t3) + load(RES_M / "t2_mem0_native_matrix_3src_wb.json")["valid_events"] + load(RES_M / "mem0_native_matrix_para.json")["valid_events"]
    first_loss = (mm()["events_by_order"]["A-B"]["green_false_block"] + sum(three_first(f)[0] for f in FIRST)
                  + t2_pair(True)[0] + load(RES_M / "mem0_native_matrix_para.json")["A-B"]["green_lost"])
    later_n = (mm()["events_by_order"]["B-A"]["valid"] + three_later()[1] + t2_pair(False)[1] + load(RES_M / "mem0_native_matrix_para.json")["B-A"]["n"])
    later_loss = (mm()["events_by_order"]["B-A"]["green_false_block"] + three_later()[0] + t2_pair(False)[0] + load(RES_M / "mem0_native_matrix_para.json")["B-A"]["green_lost"])
    return {"valid": valid, "first_loss": first_loss, "later_n": later_n, "later_loss": later_loss}


claim("POOL-valid", "03 / 04", "six native cohorts: valid events", 632, lambda: pooled()["valid"])
claim("POOL-later", "04 sec:mem0", "later-arrival events", 375, lambda: pooled()["later_n"])
claim("POOL-laterloss", "04 sec:mem0", "later-arrival events that lost the claim", 0, lambda: pooled()["later_loss"])
claim("POOL-loss", "04 sec:mem0", "shared-identifier losses (all first-position)", 98, lambda: pooled()["first_loss"])


def paths() -> tuple[int, bool]:
    """Shared-claim paths over the six cohorts. In the two-of-three cohort the counted claim is the one
    stated by B and C only (two_of_three_claim_paths), not the three-source shared claim in that run."""
    a = load(RES_M / "analysis_native_cohorts.json")
    lost = 0; ok = True
    groups = [c["green_paths_by_outcome"] for c in a["cohorts"] if "two-of-three" not in c["cohort"]]
    groups.append(a["two_of_three_claim_paths"]["paths"])
    for g in groups:
        for p, k in g.items():
            if p.endswith("-> lost"):
                lost += k; ok &= "silent-skip" in p
            else:
                ok &= "ADD" in p
    return (lost, ok)


claim("POOL-paths", "04 sec:mem0", "all 98 losses silent-skip; every survival had a later add", (98, True), paths)
claim("X-para", "06 Limitations", "planted records / events in paraphrase cohort", (7, 5),
      lambda: tuple(next((c["cross_attributed_records"], c["events_with_cross_attribution"]) for c in load(RES_M / "analysis_native_cohorts.json")["cohorts"] if "paraphrased" in c["cohort"])))

# ---- Intervention (Table 6) ------------------------------------------------------------------------
def bcore() -> dict:
    return load(RES_C / "b_core_infer_true_binding.json")["summary"]


claim("I-stock", "Table 6", "tag-deletion baseline: shared claim lost", (28, 78), lambda: (bcore()["stock_per_class"]["green"]["over_redaction"], bcore()["stock_per_class"]["green"]["n"]))
claim("I-bind", "Table 6", "support supplied: shared claim lost", (0, 78), lambda: (bcore()["binding_per_class"]["green"]["over_redaction"], bcore()["binding_per_class"]["green"]["n"]))
claim("I-res-bind", "Table 6", "support supplied: residue (A's label)", (1, 78), lambda: (bcore()["binding_per_class"]["blue"]["leak"], bcore()["binding_per_class"]["blue"]["n"]))
claim("I-res-stock", "Table 6", "tag-deletion baseline: residue (A's label)", (2, 78), lambda: (bcore()["stock_per_class"]["blue"]["leak"], bcore()["stock_per_class"]["blue"]["n"]))
claim("I-extracted", "04 sec:rq3", "extracted events / clean ingest", (80, 78), lambda: (bcore()["n_events_extracted"], bcore()["n_events_clean_ingest"]))
claim("I-proj", "04 sec:rq3", "executed store matches the clause projection in all events", True, lambda: bcore()["projection_consistent_all"])


def fusion() -> tuple[int, int]:
    ev = [e for e in load(RES_C / "b_core_infer_true_binding.json")["events"] if e.get("ingest_ok")]
    fused = [e for e in ev if e.get("fusion")]
    mixed = [e for e in fused if any({"blue", "green"} <= set(r["codes"]) for r in e["fusion"])]
    return (len(fused), len(mixed))


claim("I-fusion", "04 sec:rq3", "events with fused records (of 78); of those, fused claims needing different decisions", (27, 1), fusion,
      note="'different decisions' approximated as a record holding both A's label (blue) and the shared id (green), joint ignored")
claim("I-ledger", "Table 6", "fixture-assisted arm: shared claim kept", (40, 40),
      lambda: (load(RES_M / "mem0_support_ledger_repair_v3.json")["green_preserved_events"], load(RES_M / "mem0_support_ledger_repair_v3.json")["events"]))
claim("I-ledger-res", "Table 6", "fixture-assisted arm: residue", (0, 40),
      lambda: (load(RES_M / "mem0_support_ledger_repair_v3.json")["blue_residual_events"], load(RES_M / "mem0_support_ledger_repair_v3.json")["events"]))

# ---- Recovery check ---------------------------------------------------------------------------------
def recov(view: str) -> dict:
    return load(RES_R / "recov_local_gemma3-12b_n48_j1_report_rescored.json")["confusion"][view]


claim("R-write", "04 recovery", "support class recovered with sources visible", (184, 192),
      lambda: (sum(recov("writetime")[c].get(c, 0) for c in recov("writetime")), sum(sum(v.values()) for v in recov("writetime").values())))
claim("R-1hop", "04 recovery", "recovered from the one-round note", (11, 192),
      lambda: (sum(recov("posthoc_1hop")[c].get(c, 0) for c in recov("posthoc_1hop")), sum(sum(v.values()) for v in recov("posthoc_1hop").values())))
claim("R-none", "04 recovery", "no determinate class from the one-round note", (102, 192),
      lambda: (sum(v.get("NONE", 0) for v in recov("posthoc_1hop").values()), sum(sum(v.values()) for v in recov("posthoc_1hop").values())))

# ---- Answer surface (Table 4) -----------------------------------------------------------------------
def ana(name: str) -> dict:
    return load(RES_C / name)


CASES35 = lambda: len(ana("nativereader_reblind_ANALYSIS.json")["query_sensitivity_per_case"])  # noqa: E731
claim("A-cases", "04 answer", "cases in the reader study", 35, CASES35)
claim("A-pre", "Table 4", "pre-deletion, strict: probes", (69, 104), lambda: (ana("nativereader_strict_baseline_ANALYSIS.json")["strict_confirmed_probes"], ana("nativereader_strict_baseline_ANALYSIS.json")["rubric_confirmed_probes"]))
claim("A-pre-c", "Table 4", "pre-deletion, strict: cases", (24, 35), lambda: (ana("nativereader_strict_baseline_ANALYSIS.json")["n_strict_cases"], CASES35()))
claim("A-rubric", "Table 4", "post-deletion rubric: probes, cases", (45, 14), lambda: (ana("nativereader_strict_human_ANALYSIS_v2.json")["rubric_confirmed_probes"], ana("nativereader_strict_human_ANALYSIS_v2.json")["n_rubric_cases"]))
claim("A-strict", "Table 4", "post-deletion strict initial: probes, cases", (35, 11), lambda: (ana("nativereader_strict_human_ANALYSIS_v2.json")["strict_confirmed_probes"], ana("nativereader_strict_human_ANALYSIS_v2.json")["n_strict_cases"]))
claim("A-seven", "04 answer", "initial strict pass: cases with all four probes confirmed (rubric: 8)", (7, 8),
      lambda: (sum(1 for c in ana("nativereader_strict_human_ANALYSIS_v2.json")["per_case"].values() if c["strict_yes"] == 4),
               sum(1 for c in ana("nativereader_strict_human_ANALYSIS_v2.json")["per_case"].values() if c["probes"] == 4)))
claim("A-scripted", "Table 4", "post-deletion scripted: probes, cases", (32, 9), lambda: (ana("nativereader_strict_predicate_ANALYSIS.json")["strict_confirmed_probes"], ana("nativereader_strict_predicate_ANALYSIS.json")["n_strict_cases"]))
claim("A-unused", "Table 4", "first sheet (unused): probes, cases", (5, 4), lambda: (ana("nativereader_strict_human_ANALYSIS_v1_secondary-qualifier-reading.json")["strict_confirmed_probes"], ana("nativereader_strict_human_ANALYSIS_v1_secondary-qualifier-reading.json")["n_strict_cases"]))
claim("A-edge", "Table 4", "edge-only search: assertions / probes, cases", (0, 136, 34), lambda: (ana("nativereader_defaultsearch_AUTO.json")["post_probes_answer_contains_identifier"], ana("nativereader_defaultsearch_AUTO.json")["post_probes"], ana("nativereader_defaultsearch_AUTO.json")["stores_post"]))
claim("A-retest-cases", "Table 4", "post-deletion strict retest: cases", 14, lambda: len(ana("nativereader_second_annotator_ANALYSIS.json")["second_annotator"]["strict_cases"]))
claim("A-kappa", "04 answer", "within-annotator kappa on the assertion label (2 d.p.)", 0.99, lambda: round(ana("nativereader_second_annotator_ANALYSIS.json")["agreement_ASSERTS"]["kappa"], 2))
claim("A-fullctx", "06 Limitations", "whole-store reader asserts in cases (of 34)", (13, 34), lambda: (ana("nativereader_fullctx_ANALYSIS.json")["n_strict_cases"], ana("nativereader_fullctx_ANALYSIS.json")["n_cases"]))
claim("A-bonly", "Table 4", "B-only store: asserted probes", (0, 140),
      lambda: (ana("nativereader_second_annotator_ANALYSIS.json")["bonly_asserts_second"] + 0, ana("nativereader_reblind_ANALYSIS.json")["n_b_only"]),
      note="second annotator's B-only assertions over 140 B-only probes; first-pass B-only is in reblind controls")


def by_extractor() -> tuple:
    # 35 cases = those with post-deletion probes. The gemma3:12b fallback pass (nativereader_recovery_results.json)
    # re-ran the failed cases; the rest completed under llama3.1:8b.
    cases = set(ana("nativereader_reblind_ANALYSIS.json")["query_sensitivity_per_case"])
    strict = set(ana("nativereader_strict_human_ANALYSIS_v2.json")["strict_cases"])
    gemma = {r["id"] for r in ana("nativereader_recovery_results.json")["rows"]} & cases
    llama = cases - gemma
    return (len(llama & strict), len(llama), len(gemma & strict), len(gemma))


claim("A-extractor", "04 answer", "initial strict leaks by extractor: llama (k, n), gemma (k, n)", (9, 21, 2, 14), by_extractor)

# ---- Causal retrieval-intervention test (04 "Is the retrieved window the cause?"; 06 window sweep) ------------
def causal_events() -> dict:
    import glob
    d = {}
    for f in glob.glob(str(RES_M / "causal" / "mistral-latest-*.json")):
        e = json.loads(Path(f).read_text())
        d[(e["case"], e["n"], e["mode"], e["rep"])] = e
    assert len(d) == 440, f"expected 440 causal events, found {len(d)}"
    return d


def causal_loss(n: int, mode: str, rep: int = 1) -> tuple[int, int]:
    es = [e for k, e in causal_events().items() if k[1:] == (n, mode, rep) and e["eligible"] and e["a_shared_records_in_base"] >= 1]
    return sum(e["loss"] for e in es), len(es)


def causal_sign_p(n: int, x: str, y: str) -> float:
    import math
    ev = causal_events()
    cs = sorted({k[0] for k in ev})
    b = sum(1 for c in cs if ev[(c, n, x, 1)]["loss"] and not ev[(c, n, y, 1)]["loss"])
    c_ = sum(1 for c in cs if not ev[(c, n, x, 1)]["loss"] and ev[(c, n, y, 1)]["loss"])
    m = b + c_
    return 1.0 if m == 0 else min(1.0, 2 * sum(math.comb(m, i) for i in range(min(b, c_) + 1)) / 2 ** m)


def causal_flagged() -> tuple[int, int, int, int]:
    ev = causal_events()
    cs = sorted({k[0] for k in ev})
    fl = [c for c in cs if ev[(c, 0, "clearmsgs", 1)]["prompt_has_A_raw_text"]]
    same = [c for c in cs if ev[(c, 0, "dropclear", 1)]["prompt_has_A_raw_text"]] == fl
    un = [c for c in cs if c not in fl]
    return len(fl), int(same), sum(ev[(c, 0, "clearmsgs", 1)]["loss"] for c in fl), sum(ev[(c, 0, "clearmsgs", 1)]["loss"] for c in un)


claim("C-N0", "04 causal", "empty store: pass, drop, clearmsgs, dropclear losses (of 40 each)", ((32, 40), (1, 40), (9, 40), (0, 40)),
      lambda: tuple(causal_loss(0, m) for m in ("pass", "drop", "clearmsgs", "dropclear")))
claim("C-N30", "04 causal", "30 related memories: pass, drop, rank1, rank5, rank10 losses", ((9, 40), (2, 40), (12, 40), (14, 40), (10, 40)),
      lambda: tuple(causal_loss(30, m) for m in ("pass", "drop", "rank1", "rank5", "rank10")))
claim("C-p", "04 causal", "exact sign p: N=0 drop and clearmsgs vs pass below 0.001; N=30 drop vs pass 0.016; rank1/5/10 vs pass at least 0.25", (True, True, 0.016, True),
      lambda: (causal_sign_p(0, "drop", "pass") < 0.001 and causal_sign_p(0, "clearmsgs", "pass") < 0.001, causal_sign_p(0, "dropclear", "pass") < 0.001,
               round(causal_sign_p(30, "drop", "pass"), 3), all(causal_sign_p(30, r, "pass") >= 0.25 - 1e-9 for r in ("rank1", "rank5", "rank10"))))
claim("C-flag", "04 causal", "raw phrase still in prompt: 22 events, same cases in both conditions, loss 4 of 22 flagged vs 5 of 18 others", (22, 1, 4, 5), causal_flagged)
claim("C-repeat", "04 causal", "repeat of pass and of drop reproduces every outcome (40 of 40 each)", (True, True),
      lambda: tuple(all(causal_events()[(c, 0, m, 1)]["loss"] == causal_events()[(c, 0, m, 2)]["loss"] for c in {k[0] for k in causal_events()}) for m in ("pass", "drop")))


# ---- Not recomputable from the repo -----------------------------------------------------------------
claim("NC-joint-rules", "04 sec:joint", "reference rules: 0 of 160 must-drop and 0 of 160 must-keep", NC,
      note="live_graphiti_agt_cedar_v3_verification.json says verified:true but the replay needs agt-cedar-lifecycle, which is not in the repo")
claim("NC-node-summary", "04 RQ1", "withdrawn identifier remains in a node summary in 20 of 35 stores", NC,
      note="the stores (FalkorDB files) are not in the repo; per-probe contexts exist but this count was not mapped")


def run() -> list[dict]:
    rows = []
    for c in CLAIMS:
        r = {k: c[k] for k in ("id", "where", "text", "expected", "note")}
        if c["fn"] is None:
            r.update(status=NC, computed=None)
        else:
            try:
                got = c["fn"]()
                r["computed"] = got
                same = (got == c["expected"]) or (isinstance(got, tuple) and isinstance(c["expected"], tuple) and list(got) == list(c["expected"]))
                r["status"] = "PASS" if same else "MISMATCH"
            except Exception as e:  # noqa: BLE001
                r.update(status="ERROR", computed=f"{type(e).__name__}: {e}")
                r["trace"] = traceback.format_exc(limit=2)
        rows.append(r)
    return rows


def main() -> int:
    rows = run()
    OUT.mkdir(exist_ok=True)
    (OUT / "paper_counts.json").write_text(json.dumps(rows, indent=1, default=str) + "\n")
    w = max(len(r["id"]) for r in rows)
    for r in rows:
        print(f"{r['status']:>14}  {r['id']:<{w}}  {r['text']}  paper={r['expected']}  stored={r['computed']}")
    tally = {s: sum(1 for r in rows if r["status"] == s) for s in ("PASS", "MISMATCH", "ERROR", NC)}
    print("\n" + ", ".join(f"{k}: {v}" for k, v in tally.items()))
    return 1 if tally["MISMATCH"] or tally["ERROR"] else 0


if __name__ == "__main__":
    sys.exit(main())
