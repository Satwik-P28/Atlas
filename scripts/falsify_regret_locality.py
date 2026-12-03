#!/usr/bin/env python3
"""Development-only exact minimax-regret locality counterexample.

X=[0,1]^2, nominal costs (1/10,1/10); independent decision-coordinate
cost uncertainty [-2/5,3/5]^2. Slack costs, if represented, are fixed at zero.
For minimization, R(x)=max_c(c.x-min_{v in X}c.v).
In this box model the max separates:
R(x)=sum_i max(3*x_i/5, 2*(1-x_i)/5).
Each term is at least 6/25 because the increasing and decreasing affine
pieces meet at x_i=2/5; equality holds there. Thus the continuous optimum
is exactly 12/25, not merely the best grid point. No novelty claim.
"""
from fractions import Fraction as F
from itertools import product
import json

V = tuple(product((F(0),F(1)),repeat=2))
U = tuple(product((F(-2,5),F(3,5)),repeat=2))

def dot(c,x):
    return sum(a*b for a,b in zip(c,x))

def regret(x, vertices=V):
    if len(x)!=2 or any(not 0<=a<=1 for a in x):
        raise ValueError("decision outside box")
    return max(dot(c,x)-min(dot(c,v) for v in vertices) for c in U)

def separable(x):
    return sum(max(F(3,5)*a,F(2,5)*(1-a)) for a in x)

def main():
    nominal=(F(0),F(0))
    local=tuple(v for v in V if sum(v)<=1)
    optimum=(F(2,5),F(2,5))
    assert regret(nominal,local)==F(2,5)
    assert regret(nominal)==F(4,5)
    assert regret(optimum)==F(12,25)
    vertex_regrets=tuple(regret(v) for v in V)
    assert min(vertex_regrets)==F(4,5)
    grid=tuple(product((F(i,20) for i in range(21)),repeat=2))
    assert len(grid)==441
    for x in grid:
        assert regret(x)==separable(x)
        assert regret(x)>=F(12,25)
    assert all(regret(v)>regret(optimum) for v in V)
    try:
        regret((F(-1),F(0)))
    except ValueError:
        pass
    else:
        raise AssertionError("infeasible point accepted")
    print(json.dumps({"scope":"exact rational synthetic box, fixed zero slack costs",
        "nominal_global_regret":str(regret(nominal)),
        "nominal_local_estimate":str(regret(nominal,local)),
        "continuous_optimum":str(regret(optimum)),
        "optimum_coordinates":[str(x) for x in optimum],
        "vertex_regrets":[str(x) for x in vertex_regrets],"grid_controls":len(grid)},sort_keys=True))
if __name__ == "__main__":
    main()
