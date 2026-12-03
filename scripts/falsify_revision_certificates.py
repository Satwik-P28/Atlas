#!/usr/bin/env python3
"""Fresh, deterministic development falsification of revision regret certificates.

No market performance, formal floating-point enclosure, or prospective claim.
Each trial uses independently implemented OSQP and Clarabel reference solves.
"""
import argparse
import hashlib
import json
import math
import time
from pathlib import Path
import numpy as np
from atlas.decision.problem import mean_variance_problem
from atlas.decision.qp import solve
from atlas.decision.reference import solve_osqp, solve_clarabel
from atlas.decision.certificate import certify_revision_impact
from atlas.decision.revision import EvidenceRevision, InputSensitivity, compile_revisions

CLOCK="2024-11-01T21:00:00Z"
AUDIT="2024-11-05T12:00:00Z"

def scalar_observation(problem, weights):
    """Independent scalar recomputation from declared parameters, not solver helpers."""
    w=tuple(map(float,weights))
    n=len(problem.variables)
    if len(w)!=n or not all(map(math.isfinite,w)):
        raise ValueError("invalid reference weights")
    q=problem.risk_matrix
    cost=math.fsum(float(problem.linear_costs[i])*w[i] for i in range(n))
    quadratic=0.5*math.fsum(w[i]*float(q[i][j])*w[j] for i in range(n) for j in range(n))
    residual=max(0.0,abs(math.fsum(w)-problem.budget),
        max(lo-x for lo,x in zip(problem.lower,w)),
        max(x-hi for x,hi in zip(w,problem.upper)),
        *(math.fsum(a*x for a,x in zip(row.coefficients,w))-row.bound for row in problem.inequalities))
    return cost+quadratic,residual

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
    values=[float(r.objective) for r in refs]
    independent=[scalar_observation(revised,r.weights) for r in refs]
    decision_value,decision_violation=scalar_observation(revised,w.weights)
    spread=abs(values[0]-values[1])
    scale=max(1.0,*map(abs,values))
    tol=1e-8*scale
    row={"seed":seed,"dimension":n,"delta":delta,"problem_sha":base.digest(),"revised_sha":revised.digest(),
         "reference_status":[r.status for r in refs],"reference_objectives":values,"reference_spread":spread,
         "numerical_tolerance":tol,"scope":"synthetic development",
         "base_problem":base.canonical_payload(),"revised_problem":revised.canonical_payload(),
         "decision_weights":list(map(float,w.weights)),
         "reference_weights":[list(map(float,r.weights)) for r in refs],
         "independent_reference_observations":independent,
         "independent_decision_objective":decision_value,"independent_decision_violation":decision_violation}
    if decision_violation>tol or any(v>tol or abs(f-reported)>tol for (f,v),reported in zip(independent,values)):
        return {**row,"status":"independent_oracle_disagreement"}
    if not all(r.feasible and math.isfinite(r.objective) and r.status.lower()=="solved" for r in refs) or spread>tol:
        return {**row,"status":"inconclusive_reference"}
    started=time.perf_counter_ns()
    cert=certify_revision_impact(base,w.weights,compiled,decision_dual=w.dual)
    row["certificate_ns"]=time.perf_counter_ns()-started
    actual=decision_value-min(v for v,_ in independent)
    # Adding shift to all costs adds the same constant on the budget hyperplane.
    shift=0.125
    shifted=revised.replace(linear_costs=tuple(c+shift for c in revised.linear_costs))
    shifted_values=[scalar_observation(shifted,x)[0] for x in [w.weights,*[r.weights for r in refs]]]
    shifts=[shifted_values[0]-decision_value,*[x-v for x,(v,_) in zip(shifted_values[1:],independent)]]
    row["constant_cost_shift_residuals"]=[x-shift*revised.budget for x in shifts]
    if max(map(abs,row["constant_cost_shift_residuals"]))>tol:
        return {**row,"status":"metamorphic_oracle_disagreement"}
    bound=cert.bounded.get("regret_upper_bound")
    row.update(reference_regret=actual,reported_bound=bound,verdict=cert.verdict)
    if bound is None or cert.bounded.get("bound_valid") is not True:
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
