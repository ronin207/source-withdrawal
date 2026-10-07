#!/usr/bin/env python3
"""Committed, read-only classifier for revoke_B joint SURVIVORS (Approach ii, llama3.1).

Replaces the drifting hand-counts (13/2/5, 8/2/10). Deterministic labels from the saved
evidence, one per (system, case). Four classes:
  conditional_rule_intact  : conditional marker AND an "and"-joined pair of conditions (both conjuncts named)
  conditional_rule_partial : conditional marker but no "and"-joined pair (split / dropped / truncated conjunct)
  relation_or_reference    : no conditional marker; joint code appears only in relation edges / entity refs
  established_assertion    : an explicit establishment predicate ("is established", "in effect") on the joint code
Retaining an intact/partial RULE after withdrawing B is A's own content and NOT a violation.
relation_or_reference and established_assertion are the leak candidates.
Also cross-references the reader test (ESTABLISHED cases) so the coincidence can be checked by key.
"""
import json, re
from pathlib import Path
LG = Path(__file__).resolve().parent / "results"
OUT = LG / "joint_survivor_classification.json"

COND = re.compile(r'\bwhen\b|\bif\b|only when')
JREQ = re.compile(r'joint-\S+ requires')          # "JOINT-X requires <condition>" = a condition on the joint
ESTAB = re.compile(r'\b(is|was|are|been)\s+established|established for|\bin effect\b')

def survivor_text(e, sysname):
    jc = (e.get('codes', {}) or {}).get('joint', '')
    if sysname == 'cognee':
        return (e.get('after_context', {}) or {}).get('joint', '') or ''
    j = e['after']['joint']
    parts = []
    for f in j.get('edge_evidence', []) or []: parts.append(f)                 # the joint's RELATES_TO facts
    for n in j.get('node_evidence', []) or []:                                 # only the joint's OWN node
        if jc.lower() in (n.get('name') or '').lower():
            parts.append(n.get('summary') or '')
    for m in j.get('evidence', []) or []: parts.append(m if isinstance(m, str) else str(m))  # mem0 records
    return ' \n '.join(p for p in parts if p)

def classify(t):
    tl = t.lower()
    has_cond = bool(COND.search(tl)) or bool(JREQ.search(tl))
    has_and = ' and ' in tl
    if ESTAB.search(tl) and not has_cond:
        return 'established_assertion'
    if has_cond and has_and:
        return 'conditional_rule_intact'
    if has_cond:
        return 'conditional_rule_partial'
    return 'relation_or_reference'

def reader_established(fn, system):
    try:
        d = json.loads((LG / fn).read_text())
        return {r['case'] for r in d['rows']
                if r.get('system') == system and r['after_label'] == 'ESTABLISHED'}
    except Exception:
        return set()

def main():
    from collections import Counter
    zep_reader = reader_established('reader_assertedanswer_result.json', 'zep')  # Zep+Mem0 combined file
    cog_reader = reader_established('reader_assertedanswer_cognee.json', 'cognee')
    out = {}
    for sysname, fn in (('zep', 'zep_approachii_result-llama318b.json'),
                        ('mem0', 'mem0_approachii_result-llama318b.json'),
                        ('cognee', 'cognee_approachii_result-llama318b.json')):
        d = json.loads((LG / fn).read_text())
        rows = []
        for e in d['events']:
            if not e.get('ingest_ok') or e['revocation'] != 'revoke_B':
                continue
            ret = e['after']['joint']['retrievable'] if sysname != 'cognee' else e['after_retrievable']['joint']
            if not ret:
                continue
            t = survivor_text(e, sysname)
            rows.append({'case': e['case'], 'label': classify(t), 'text': t[:180]})
        tally = Counter(r['label'] for r in rows)
        candidates = sorted(r['case'] for r in rows if r['label'] in ('relation_or_reference', 'established_assertion'))
        out[sysname] = {'n': len(rows), 'tally': dict(tally), 'candidates': candidates,
                        'per_case': {r['case']: r['label'] for r in rows}}
        print(f"\n=== {sysname} (n={len(rows)}) ===  {dict(tally)}")
        for r in rows:
            print(f"   {r['case']:6} {r['label']:26} | {r['text'][:90]}")
        print(f"   candidates (relation/assertion): {candidates}")
    # cross-check the peer's observation for zep
    zc = set(out['zep']['candidates'])
    print(f"\nZep relation/assertion candidates: {sorted(zc)}")
    print(f"Zep reader-ESTABLISHED cases:       {sorted(zep_reader)}")
    print(f"  in candidates not reader-ESTAB: {sorted(zc - zep_reader)}")
    print(f"  reader-ESTAB not in candidates: {sorted(zep_reader - zc)}")
    OUT.write_text(json.dumps({'classifier': 'committed v1', 'systems': out,
                               'zep_reader_established': sorted(zep_reader),
                               'cognee_reader_established': sorted(cog_reader)}, indent=2) + "\n")
    print("\nwrote", OUT.relative_to(LG.parent))

if __name__ == '__main__':
    main()
