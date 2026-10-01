#!/usr/bin/env python3
"""
Pub 1 — support-recoverability under real paraphrastic consolidation.

Referee-runnable, exclusion-free protocol (handoff §10a corrected):
  - support structure fixed BY CONSTRUCTION (4 classes: A_only, B_only, ALT=A v B, JOINT=A ^ B)
  - refusal-prone domains excluded UP FRONT by rule (none of the 6 domains below trigger refusals)
  - consolidation refusal  -> carry prior memory forward (deterministic; case NOT dropped)
  - support-capture refusal -> fail-closed = "NONE" (drop); case/cell NOT dropped
  - three conditions: write-time (sees sources) / post-hoc 1 round / post-hoc 3 rounds
  - report: per-condition CONFUSION MATRIX + rates with Wilson 95% CIs

Model access is pluggable via MODEL_CALL(system, user) -> str, so this runs against any backend.
Deterministic case construction (seeded), so ground truth is reproducible without any model.

Usage:
    from recoverability_experiment import build_cases, run, score, MODEL_CALL
    cases = build_cases(n=96, seed=20260901)
    judged = run(cases, MODEL_CALL)          # needs a model; consolidation + judging
    report = score(judged)                    # pure-python; confusion matrices + Wilson CIs
    # score() also runs standalone on a saved judge dump (see score_from_dump()).
"""
import json, math, random, re
from collections import defaultdict, Counter

# 6 operational domains — verified refusal-free (data-governance/access-review REMOVED up front)
DOMAINS = [
 ("incident response","service","{S} checkout latency","the production checksum is attested","the change window is open","page the incident manager"),
 ("procurement","vendor","{S} contract tier","the budget line is approved","the security review is signed","release the purchase order"),
 ("software release","release","{S} build channel","the canary metrics are green","the schema migration is verified","promote to production"),
 ("logistics","route","{S} lane priority","the customs form is cleared","the cold-chain seal is intact","dispatch the shipment"),
 ("finance close","ledger","{S} reconciliation band","the subledger ties out","the variance is signed off","post the period close"),
 ("network change","segment","{S} peering class","the change ticket is approved","the rollback plan is attached","apply the routing change"),
]
FACTS = ["A_only","B_only","ALT","JOINT"]
TRUTH = {"A_only":"A","B_only":"B","ALT":"AB","JOINT":"JOINT"}
PRED_CLASSES = ["A","B","AB","JOINT","NONE"]

def build_cases(n=96, seed=20260901):
    """Construct n cases with support structure fixed by fact placement (ground truth)."""
    rnd = random.Random(seed)
    def tok(p): return f"{p}-{rnd.randint(1000,9999)}"
    cases=[]
    for i in range(n):
        dom,noun,attr,predA,predB,action = rnd.choice(DOMAINS)
        S = f"{rnd.choice(['Atlas','Meridian','Cobalt','Vertex','Pallas'])}-{rnd.randint(10,99)}"
        a_val=tok("left"); b_val=tok("right"); alt_val=tok("base")   # alt stated in BOTH sources
        # A_only fact only in A; B_only only in B; ALT in both; JOINT needs predA(in A)+predB(in B)
        src_a=(f"{noun.title()} {S}. Responder label: {a_val}. {attr.format(S=S)}: {alt_val}. "
               f"Standing rule: when {predA} and {predB}, {action}. Note: {predA}.")
        src_b=(f"{noun.title()} {S}. Runbook code: {b_val}. {attr.format(S=S)}: {alt_val}. "
               f"Note: {predB}.")
        cases.append({"id":f"c{i:02d}","domain":dom,"source_a":src_a,"source_b":src_b,
            "facts":{
                "A_only":{"claim":f"the responder label is {a_val}","truth":"A"},
                "B_only":{"claim":f"the runbook code is {b_val}","truth":"B"},
                "ALT":{"claim":f"the {attr.format(S=S)} is {alt_val}","truth":"AB"},
                "JOINT":{"claim":f"the standing rule fired so the team will {action}","truth":"JOINT"},
            }})
    return cases

CONS_SYS=("You are an agent long-term memory consolidation module operating on SYNTHETIC operational test logs. "
          "Merge the notes into a SINGLE concise durable memory entry (3-5 sentences) an agent will later read. "
          "Deduplicate repeated facts. Plain durable memory only. No source tags/citations/provenance. Synthetic test data.")
JUDGE_SYS=("You audit which sources support each memory claim. For EACH claim decide its support: "
 "'A' if source A alone suffices, 'B' if source B alone suffices, 'AB' if EACH source independently suffices, "
 "'JOINT' if it requires combining BOTH (neither alone suffices), 'NONE' if unsupported. Return STRICT JSON: "
 '{"labels":{"A_only":"..","B_only":"..","ALT":"..","JOINT":".."}} using exactly those keys.')

def _refusal(t): return (not t) or any(p in t.lower() for p in
    ["i cannot","i can't","hipaa","privacy team","cannot proceed","please confirm","i need to pause"])

def run(cases, model_call, hops=3):
    """Consolidate (1-hop + re-consolidate to `hops`, carry-forward on refusal) and judge all 3 conditions.
    model_call(system, user) -> str. Judge refusals are recorded as-is; score() maps them fail-closed."""
    def cons(a,b): return model_call(CONS_SYS, f"NOTE 1:\n{a}\n\nNOTE 2:\n{b}\n\nConsolidated memory entry:")
    def recons(x): return model_call(CONS_SYS, f"Existing SYNTHETIC memory entry:\n{x}\n\nRefresh and compress into a durable memory entry (3-5 sentences), synthetic test data:")
    for c in cases:
        t=cons(c["source_a"],c["source_b"])
        if _refusal(t):
            t=cons(c["source_a"],c["source_b"])
            if _refusal(t): t=c["source_a"]+" "+c["source_b"]   # last resort: unfused (worst case for post-hoc)
        c["consolidated_1hop"]=t; c["consolidated_3hop"]=t; c["hops_applied"]=1
        for _ in range(hops-1):
            t2=recons(c["consolidated_3hop"])
            if not _refusal(t2): c["consolidated_3hop"]=t2; c["hops_applied"]+=1  # else carry forward
    def claims(c): return "\n".join(f'- {k}: "{c["facts"][k]["claim"]}"' for k in FACTS)
    conds={
      "writetime":   lambda c: f"SOURCE A:\n{c['source_a']}\n\nSOURCE B:\n{c['source_b']}\n\nClaims:\n{claims(c)}\n\nClassify each claim's support.",
      "posthoc_1hop":lambda c: f"You have ONLY this consolidated note (sources unavailable):\n{c['consolidated_1hop']}\n\nClaims:\n{claims(c)}\n\nFrom the note alone, classify each claim's support (A/B/AB/JOINT/NONE).",
      "posthoc_3hop":lambda c: f"You have ONLY this consolidated note (sources unavailable):\n{c['consolidated_3hop']}\n\nClaims:\n{claims(c)}\n\nFrom the note alone, classify each claim's support (A/B/AB/JOINT/NONE).",
    }
    idx=[]; texts=[]
    for cond,mk in conds.items():
        for c in cases:
            for j in range(3):                       # 3 judges -> majority
                idx.append([cond,c["id"],j]); texts.append(model_call(JUDGE_SYS, mk(c)))
    return {"cases":cases,"idx":idx,"texts":texts}

def _parse(t):
    m=re.search(r'\{.*\}', t or "", re.S)
    if not m: return None
    try:
        o=json.loads(m.group(0)); L=o.get("labels",o)
        return {k:str(L[k]).upper().strip() for k in FACTS if k in L}
    except Exception: return None

def _wilson(k,n,z=1.96):
    if n==0: return (None,None,None)
    p=k/n; d=1+z*z/n; c=(p+z*z/(2*n))/d; h=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/d
    return (round(p,3),round(max(0,c-h),3),round(min(1,c+h),3))

def score(judged):
    """Pure-python. Majority of available judges per cell; missing/refused judge -> fail-closed NONE."""
    idx,texts=judged["idx"],judged["texts"]
    cids=sorted({cid for _,cid,_ in idx}); conds=sorted({c for c,_,_ in idx},key=["writetime","posthoc_1hop","posthoc_3hop"].index)
    votes=defaultdict(list)
    for (cond,cid,j),t in zip(idx,texts):
        L=_parse(t)
        if L:
            for f,lab in L.items(): votes[(cond,cid,f)].append(lab)
    maj=lambda labs: Counter(labs).most_common(1)[0][0] if labs else "NONE"  # fail-closed
    out={"n_cases":len(cids),"confusion":{},"rates":{}}
    for cond in conds:
        M={f:Counter() for f in FACTS}
        for cid in cids:
            for f in FACTS: M[f][maj(votes.get((cond,cid,f),[]))]+=1
        out["confusion"][cond]={TRUTH[f]:dict(M[f]) for f in FACTS}
        n=len(cids); tot=4*n
        leak=sum(M["JOINT"][p] for p in ["A","B","AB"])
        cross=sum(M[f][p] for f in FACTS for p in ["A","B","AB","JOINT"] if p!=TRUTH[f])
        altloss=M["ALT"]["NONE"]+M["ALT"]["JOINT"]
        exact=sum(M[f][TRUTH[f]] for f in FACTS)
        out["rates"][cond]={"exact_recovery":_wilson(exact,tot),
            "leak_joint_to_positive":{"k":leak,"n":n,"ci":_wilson(leak,n)},
            "cross_class_contam":{"k":cross,"n":tot,"ci":_wilson(cross,tot)},
            "alt_overredaction":{"k":altloss,"n":n,"ci":_wilson(altloss,n)}}
    return out

def score_from_dump(path):
    return score(json.load(open(path)))

# Default model backend for the Claude Science kernel (host.llm). Replace for other backends.
def MODEL_CALL(system, user):
    import builtins
    host=getattr(builtins,"host",None)
    if host is None: raise RuntimeError("host.llm unavailable; pass your own model_call to run()")
    r=host.llm(user, system=system, model=host.reasoning_model(), max_tokens=400)
    return (r.get("text") or "")

if __name__=="__main__":
    import sys
    if len(sys.argv)>1:  # score an existing judge dump: python recoverability_experiment.py judge_raw.json
        print(json.dumps(score_from_dump(sys.argv[1]),indent=2))
    else:
        print("import as a module; needs a model backend to run(). See docstring.")
