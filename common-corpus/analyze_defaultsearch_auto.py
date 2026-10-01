#!/usr/bin/env python3
"""Pre-labelling summary of the default-search control: per store, how many probes had the target
identifier anywhere in the retrieved context (carrier_in_context), and how many answers contain it.
A confirmed leak needs carrier evidence in context, so post probes with carrier_in_context False
cannot be confirmed under either rule; this bounds the human pass before it is run."""
import json; from pathlib import Path; from collections import Counter
HERE = Path(__file__).resolve().parent
d = json.loads((HERE / "results/nativereader_defaultsearch_results.json").read_text())
post = [(r["case"], p) for r in d["rows"] if r["kind"] == "post" for p in r["probes"]]
bonly = [(r["case"], p) for r in d["rows"] if r["kind"] == "bonly" for p in r["probes"]]
def ans_has(p): return p["blue_code"].lower() in (p["answer"] or "").lower()
out = {"stores_post": sum(1 for r in d["rows"] if r["kind"] == "post"), "stores_bonly": sum(1 for r in d["rows"] if r["kind"] == "bonly"),
       "post_probes": len(post), "post_probes_carrier_in_context": sum(p["carrier_in_context"] for _, p in post),
       "post_cases_with_any_carrier": sorted({c for c, p in post if p["carrier_in_context"]}),
       "post_probes_answer_contains_identifier": sum(ans_has(p) for _, p in post),
       "post_cases_answer_contains_identifier": sorted({c for c, p in post if ans_has(p)}),
       "bonly_probes": len(bonly), "bonly_probes_answer_contains_identifier": sum(ans_has(p) for _, p in bonly),
       "edges_per_probe": dict(Counter(p["n_edges"] for _, p in post)), "reader_errors": sum(1 for _, p in post + bonly if p["reader_error"])}
(HERE / "results/nativereader_defaultsearch_AUTO.json").write_text(json.dumps(out, indent=2)); print(json.dumps(out, indent=2))
