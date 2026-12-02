#!/usr/bin/env python3
"""Paired issuer-level analysis of exposed answer-semantics development evidence.

The unit of resampling is the issuer, never individual correlated questions.
This is an exploratory diagnostic, not a new holdout or a population guarantee.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import random
import statistics

def analyze(report, question_doc, seed=20261201):
    if report["evaluation_label"] != "post_holdout_development":
        raise ValueError("expected explicitly exposed development cohort")
    questions = {q["id"]: q for q in question_doc["questions"]}
    if len(questions) != len(question_doc["questions"]):
        raise ValueError("duplicate question IDs")
    pairs = {}
    for row in report["results"]:
        key = (row["id"], row["runner"])
        if key in pairs or key[0] not in questions or key[1] not in {"baseline","geometry"}:
            raise ValueError("unexpected or duplicate result")
        pairs[key] = row
    if set(pairs) != {(q,arm) for q in questions for arm in ("baseline","geometry")}:
        raise ValueError("incomplete paired results")
    issuers = collections.defaultdict(list)
    errors = []
    for qid, q in questions.items():
        a,b = (pairs[qid,arm] for arm in ("baseline","geometry"))
        if a.get("gold_class") != b.get("gold_class"):
            raise ValueError("inconsistent gold classification")
        if any(r.get("status") in {"runner_error","error","evidence_missing"} for r in (a,b)):
            errors.append(qid)
        if a["gold_class"] == "xbrl_verified":
            if not all(type(r.get("correct")) is bool for r in (a,b)):
                raise ValueError("missing correctness outcome")
            issuers[q["issuer_cik"]].append(int(b["correct"])-int(a["correct"]))
    if not issuers or errors:
        raise ValueError(f"incomplete evidence: {errors}")
    # Equal issuer weighting; deliberately differs from question-micro accuracy.
    effects = [statistics.mean(rows) for _,rows in sorted(issuers.items())]
    rng = random.Random(seed)
    draws = sorted(statistics.mean(rng.choices(effects,k=len(effects))) for _ in range(10000))
    counts = collections.Counter((pairs[q,"baseline"]["status"],pairs[q,"geometry"]["status"]) for q in questions)
    return {"scope":"exposed development; no prospective or generalization claim",
            "issuer_count":len(effects),"question_count":len(questions),
            "macro_paired_exact_accuracy_delta":statistics.mean(effects),
            "descriptive_cluster_bootstrap_ci95":[draws[250],draws[9749]],
            "issuer_effects":[{"issuer":i,"answerable":len(v),"delta":statistics.mean(v)} for i,v in sorted(issuers.items())],
            "status_transitions":[{"baseline":a,"geometry":b,"count":n} for (a,b),n in sorted(counts.items())],
            "limitations":["small exposed cohort","issuer-level dependencies across firms may remain","interval is exploratory"],
            "source_commit":report.get("code_commit")}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report",type=Path,required=True)
    p.add_argument("--questions",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    result=analyze(json.loads(a.report.read_text()),json.loads(a.questions.read_text()))
    result["input_sha256"]={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in (a.report,a.questions)}
    a.out.write_text(json.dumps(result,indent=2)+"\n")
    print(json.dumps(result,indent=2))
if __name__=="__main__":
    main()
