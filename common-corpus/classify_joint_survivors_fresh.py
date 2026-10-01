#!/usr/bin/env python3
"""Cognee-only rerun of the committed survivor classifier on the fresh-store result (A24).
Imports classify()/survivor_text()/reader_established() from classify_joint_survivors.py unchanged.
Writes joint_survivor_classification_cognee_fresh.json; the committed file is not touched."""
import json
from collections import Counter
from pathlib import Path
import classify_joint_survivors as c
LG = Path(__file__).resolve().parent / "results"
OUT = LG / "joint_survivor_classification_cognee_fresh.json"

def main():
    reader = c.reader_established('reader_assertedanswer_cognee_fresh.json', 'cognee')
    d = json.loads((LG / 'cognee_approachii_fresh_result-llama318b.json').read_text())
    rows = []
    for e in d['events']:
        if not e.get('ingest_ok') or e['revocation'] != 'revoke_B' or not e['after_retrievable']['joint']:
            continue
        t = c.survivor_text(e, 'cognee')
        rows.append({'case': e['case'], 'label': c.classify(t), 'text': t[:180]})
    tally = Counter(r['label'] for r in rows)
    cand = sorted(r['case'] for r in rows if r['label'] in ('relation_or_reference', 'established_assertion'))
    out = {'classifier': 'committed v1 (imported)', 'input': 'cognee_approachii_fresh_result-llama318b.json',
           'systems': {'cognee': {'n': len(rows), 'tally': dict(tally), 'candidates': cand,
                                  'per_case': {r['case']: r['label'] for r in rows}}},
           'cognee_reader_established': sorted(reader)}
    print(f"cognee fresh (n={len(rows)}) {dict(tally)}\n  candidates: {cand}\n  reader-ESTABLISHED: {sorted(reader)}")
    OUT.write_text(json.dumps(out, indent=2) + "\n"); print("wrote", OUT.name)

if __name__ == '__main__':
    main()
