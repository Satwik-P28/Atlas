#!/usr/bin/env python3
"""Fresh, deterministic development falsification of revision regret certificates.

No market performance, formal floating-point enclosure, or prospective claim.
Each trial uses independently implemented OSQP and Clarabel reference solves.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import numpy as np
from atlas.decision.problem import mean_variance_problem
from atlas.decision.qp import solve
from atlas.decision.reference import solve_osqp, solve_clarabel
from atlas.decision.certificate import certify_revision_impact
from atlas.decision.revision import EvidenceRevision, InputSensitivity, compile_revisions

CLOCK="2024-11-01T21:00:00Z"
AUDIT="2024-11-05T12:00:00Z"

def trial(seed, n, magnitude):
    rng=np.random.default_rng(seed)
    a=rng.normal(size=(n,n))
    sigma=a@a.T/n*0.04+np.eye(n)*0.01
    mu=rng.normal(0.08,0.02,size=n)
    base=mean_variance_problem(problem_id=f"fresh-{seed}-{n}",assets=[f"A{i}" for i in range(n)],
          expected_returns=mu,covariance=sigma,risk_aversion=4.0,lower=0.0,upper=0.5,budget=1.0,as_of=CLOCK)
    w=solve(base)
    idx=int(rng.integers(n))
    delta=float(rng.choice([-1,1])*magnitude)
    direction=[0.0]*n
    direction[idx]=-1.0
    rev=EvidenceRevision("r","e",f"ret_{idx}",delta,"2024-11-02T22:00:00Z")
    compiled=compile_revisions(base,[rev],[InputSensitivity(f"ret_{idx}",tuple(direction))],audit_as_of=AUDIT)
    assert compiled.status=="applied", compiled.status
    revised=compiled.problem
    refs=[solve_osqp(revised),solve_clarabel(revised)]
    values=[r.objective for r in refs]
    spread=abs(values[0]-values[1])
    scale=max(1.0,*map(abs,values))
    tol=1e-8*scale
    row={"seed":seed,"dimension":n,"delta":delta,"problem_sha":base.digest(),"revised_sha":revised.digest(),
         "reference_status":[r.status for r in refs],"reference_objectives":values,"reference_spread":spread,
         "numerical_tolerance":tol,"scope":"synthetic development"}
    if not all(r.feasible and math.isfinite(r.objective) and r.status.lower()=="solved" for r in refs) or spread>tol:
        return {**row,"status":"inconclusive_reference"}
    cert=certify_revision_impact(base,w.weights,compiled,decision_dual=w.dual)
    actual=float(revised.objective(w.weights)-min(values))
    bound=cert.bounded.get("regret_upper_bound")
    row.update(reference_regret=actual,reported_bound=bound,verdict=cert.verdict)
    if bound is None:
        return {**row,"status":"no_bound"}
    if not math.isfinite(bound) or bound+tol<max(0.0,actual):
        return {**row,"status":"counterexample"}
    return {**row,"status":"numerically_consistent"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--seed",type=int,required=True)
    p.add_argument("--count",type=int,default=24)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if not 1<=a.count<=96: p.error("count must be 1..96")
    a.out.parent.mkdir(parents=True,exist_ok=True)
    seq=np.random.SeedSequence(a.seed)
    rows=[]
    for i,child in enumerate(seq.spawn(a.count)):
        seed=int(child.generate_state(1)[0])
        n=(4,8,16)[i%3]
        magnitude=(1e-4,1e-3,1e-2,5e-2)[(i//3)%4]
        try: row=trial(seed,n,magnitude)
        except Exception as e:
            row={"seed":seed,"dimension":n,"magnitude":magnitude,"status":"harness_error","error":repr(e)[:1000]}
        rows.append(row)
        a.out.write_text(json.dumps({"seed":a.seed,"scope":"development only; numerical cross-check, not proof",
            "expected_trials":a.count,"rows":rows},indent=2,allow_nan=False)+"\n")
    counts={k:sum(r["status"]==k for r in rows) for k in sorted({r["status"] for r in rows})}
    print(json.dumps({"seed":a.seed,"counts":counts,"total":len(rows)},indent=2))
    # No vacuous pass; preserve negatives and unresolved numerical discrepancies.
    return int(counts.get("numerically_consistent",0)!=a.count)

if __name__=="__main__": raise SystemExit(main())
