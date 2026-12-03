#!/usr/bin/env python3
"""Exact rational reference for diagonal, strictly convex box/budget QPs.

Development-only falsification. Enumerates all active faces for n<=6, solving
the free-coordinate equality stationarity equations exactly. Uses Fractions
of the represented binary floats, not floating-point solver objectives.
No external data, no claim of general QP proof or novelty of active-set search.
"""
from fractions import Fraction as F
from itertools import product
import argparse
import json
import math
from pathlib import Path
import random
import time


def objective(q, c, w):
    return sum((a*x*x/2+b*x for a,b,x in zip(q,c,w)), F(0))


def optimum(q, c, lo, hi, budget):
    n=len(q)
    if not 1<=n<=6 or not all(len(x)==n for x in (c,lo,hi)):
        raise ValueError("scope: at most six diagonal coordinates")
    if any(a<=0 or l>h for a,l,h in zip(q,lo,hi)) or not sum(lo)<=budget<=sum(hi):
        raise ValueError("requires positive diagonal and feasible box/budget")
    best=None
    for face in product((-1,0,1), repeat=n):
        w=[lo[i] if s==-1 else hi[i] if s==1 else F(0) for i,s in enumerate(face)]
        free=[i for i,s in enumerate(face) if s==0]
        remaining=budget-sum(w)
        if free:
            nu=(-remaining-sum((c[i]/q[i] for i in free),F(0)))/sum((1/q[i] for i in free),F(0))
            for i in free:
                w[i]=(-c[i]-nu)/q[i]
        elif remaining:
            continue
        if sum(w)!=budget or any(not l<=x<=h for l,x,h in zip(lo,w,hi)):
            continue
        val=objective(q,c,w)
        if best is None or val<best[0]:
            best=(val,tuple(w))
    if best is None:
        raise AssertionError("no feasible face")
    # Independently verify global optimality by exact exchange KKT inequalities.
    val,w=best
    grad=[a*x+b for a,b,x in zip(q,c,w)]
    for i in range(n):
        for j in range(n):
            if w[i]>lo[i] and w[j]<hi[j] and grad[i]>grad[j]:
                raise AssertionError("nonoptimal exact active-face result")
    return val,w


def self_test():
    q=(F(1),F(1))
    lo=(F(0),)*2; hi=(F(1),)*2
    assert optimum(q,(F(0),F(0)),lo,hi,F(1))==(F(1,4),(F(1,2),F(1,2)))
    assert optimum(q,(F(-2),F(0)),lo,hi,F(1))==(F(-3,2),(F(1),F(0)))
    assert optimum((F(1,2**40),F(1)),(F(0),F(0)),lo,hi,F(1))[1]==(F(2**40,2**40+1),F(1,2**40+1))
    # Degenerate box (fixed variable) and infeasible negative control.
    assert optimum(q,(F(0),F(0)),(F(1,4),F(0)),(F(1,4),F(1)),F(1))[1]==(F(1,4),F(3,4))
    try:
        optimum(q,(F(0),F(0)),lo,hi,F(3))
    except ValueError:
        pass
    else:
        raise AssertionError("infeasible problem accepted")


def exact_inputs(problem):
    if problem.inequalities or any(x != 0 for i,row in enumerate(problem.risk_matrix) for j,x in enumerate(row) if i!=j):
        raise ValueError("non-diagonal or inequality-constrained problem outside oracle scope")
    return (tuple(F(row[i]) for i,row in enumerate(problem.risk_matrix)),
            tuple(map(F,problem.linear_costs)),tuple(map(F,problem.lower)),
            tuple(map(F,problem.upper)),F(problem.budget))


def trial(seed, exponent, revision_exponent):
    from atlas.decision.problem import ConvexDecisionProblem
    from atlas.decision.qp import DualPoint
    from atlas.decision.revision import EvidenceRevision, InputSensitivity, compile_revisions
    from atlas.decision.certificate import certify_revision_impact
    rng=random.Random(seed)
    n=4
    q=[2.0**(-exponent), 0.125, 0.25, 1.0]
    rng.shuffle(q)
    w=(0.25,)*n
    base=ConvexDecisionProblem(problem_id=f"rational-{seed}", variables=tuple(f"A{i}" for i in range(n)),
        linear_costs=tuple(-a*x for a,x in zip(q,w)),
        risk_matrix=tuple(tuple(q[i] if i==j else 0.0 for j in range(n)) for i in range(n)),
        lower=(0.0,)*n, upper=(0.5,)*n, budget=1.0, as_of="2024-11-01T21:00:00Z")
    bq,bc,bl,bh,bb=exact_inputs(base)
    base_min,_=optimum(bq,bc,bl,bh,bb)
    assert objective(bq,bc,tuple(map(F,w)))==base_min
    idx=rng.randrange(n)
    delta=rng.choice((-1,1))*2.0**(-revision_exponent)
    direction=tuple(-1.0 if i==idx else 0.0 for i in range(n))
    compiled=compile_revisions(base,[EvidenceRevision("r","e",f"ret_{idx}",delta,"2024-11-02T22:00:00Z")],
        [InputSensitivity(f"ret_{idx}",direction)],audit_as_of="2024-11-05T12:00:00Z")
    assert compiled.status=="applied", compiled.status
    revised=compiled.problem
    rq,rc,rl,rh,rb=exact_inputs(revised)
    t=time.perf_counter_ns()
    val,ref=optimum(rq,rc,rl,rh,rb)
    oracle_ns=time.perf_counter_ns()-t
    fw=tuple(map(F,w))
    assert sum(fw)==rb and all(l<=x<=h for l,x,h in zip(rl,fw,rh))
    regret=objective(rq,rc,fw)-val
    assert regret>=0
    dual=DualPoint(nu=0.0,alpha=(0.0,)*n,beta=(0.0,)*n,structure_digest=base.structure_digest())
    t=time.perf_counter_ns()
    cert=certify_revision_impact(base,w,compiled,decision_dual=dual)
    elapsed=time.perf_counter_ns()-t
    bound=cert.bounded.get("regret_upper_bound")
    valid=cert.bounded.get("bound_valid") is True
    row={"seed":seed,"diagonal_exponent":exponent,"revision_exponent":revision_exponent,
         "base":base.canonical_payload(),"revised":revised.canonical_payload(),
         "decision_weights":list(w),"reference_weights":[str(x) for x in ref],
         "exact_reference_objective":str(val),"exact_regret":str(regret),
         "regret_float":float(regret),"bound_valid":valid,"reported_bound":bound,
         "verdict":cert.verdict,"oracle_ns":oracle_ns,"certificate_ns":elapsed,
         "scope":"exact represented diagonal QP only; development"}
    if valid:
        # Strict comparison to represented bound; no tolerance laundering.
        if bound is None or not math.isfinite(bound) or F(bound)<regret:
            return {**row,"status":"counterexample"}
        return {**row,"status":"bound_verified"}
    if bound is not None or cert.verdict!="uncertified":
        return {**row,"status":"inconsistent_refusal"}
    return {**row,"status":"explicit_uncertified"}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--seed",type=int,default=20261203)
    p.add_argument("--out",type=Path)
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    self_test()
    if a.self_test:
        print("exact active-face oracle positive, corner, near-singular and infeasible controls passed")
        return 0
    if a.out is None: p.error("--out required")
    a.out.parent.mkdir(parents=True,exist_ok=True)
    rng=random.Random(a.seed)
    rows=[]
    for exponent in (3,12,24,36,44,50):
        for revision in (6,12,20,30):
            seed=rng.getrandbits(32)
            try:
                row=trial(seed,exponent,revision)
            except Exception as exc:
                row={"seed":seed,"diagonal_exponent":exponent,"revision_exponent":revision,
                     "status":"harness_error","error":repr(exc)[:1000]}
            rows.append(row)
    counts={k:sum(r["status"]==k for r in rows) for k in sorted({r["status"] for r in rows})}
    a.out.write_text(json.dumps({"seed":a.seed,"scope":"development; exact rational reference restricted to diagonal box/budget QPs","counts":counts,"rows":rows},indent=2,allow_nan=False)+"\n")
    print(json.dumps(counts,sort_keys=True))
    # Refusal is not verification. Require ordinary nonvacuous bounds, reject false bounds.
    return int(not any(r["diagonal_exponent"]==3 and r["status"]=="bound_verified" for r in rows)
               or any(r["status"] not in {"bound_verified","explicit_uncertified"} for r in rows))

if __name__=="__main__":
    raise SystemExit(main())
