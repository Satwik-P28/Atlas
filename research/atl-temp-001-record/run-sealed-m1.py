"""ATL-TEMP-001 — the single M1 run on the ATL-ORDER-002 sealed set.

One pass. The rule is frozen (§7.2): ``mechanisms.m1_candidate_vote`` with the
grammar ``atl-temp-001.parse.v1``. No second rule, no re-parse, no threshold
change, no subgroup chosen after the numbers.

Inputs are read from the sealing commit only:

    d01fc6aa825c2dc7e2a38e927b7bc3b085373e0a
    research/atl-order-002/out/questions.jsonl

The script writes two files and prints only paths, sizes and one digest, so the
output is sealed before any number is read.

    python3 research/atl-temp-001/run_sealed_m1.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "atl-order-001"))

import mechanisms  # noqa: E402
import order_common as common  # noqa: E402
import temporal_common as tc  # noqa: E402

SEAL_COMMIT = "d01fc6aa825c2dc7e2a38e927b7bc3b085373e0a"
SEALED_PATH = "research/atl-order-002/out/questions.jsonl"
OUT_FULL = ROOT / "research/atl-temp-001/results/atl-order-002-m1-run.json"
OUT_SEAL = ROOT / "research/atl-temp-001/results/atl-order-002-m1-sealed.json"

# Decision rule, §7.4, frozen before the run.
THRESHOLDS = {
    "document@1_whole": 10.0,
    "document@1_asked_older": 6.0,
    "evidence_proxy@1": -8.0,
    "evidence_proxy@5": -5.0,
    "broken_max": 3,
}


def sealed_rows() -> list[dict]:
    blob = subprocess.run(
        ["git", "cat-file", "-p", f"{SEAL_COMMIT}:{SEALED_PATH}"],
        cwd=ROOT, capture_output=True, text=True, check=True,
    ).stdout
    return [json.loads(line) for line in blob.splitlines() if line.strip()]


def main() -> int:
    rows = sealed_rows()

    records, docs, relation, skipped_evidence = [], {}, {}, 0
    for row in rows:
        accessions = [cd["accession"] for cd in row["candidate_documents"]]
        for cd in row["candidate_documents"]:
            docs.setdefault(cd["accession"], {
                "period_year": int(cd["fiscal_year"]) if cd.get("fiscal_year") is not None else None,
                "period_label": str(cd.get("fiscal_year")),
                "availability_time": cd.get("filing_date"),
                "company": cd.get("company"),
            })
        # support.document is a file name; the document is identified by URL.
        evidence_doc = None
        doc_url = row["support"].get("document_url")
        if doc_url:
            for cd in row["candidate_documents"]:
                if cd.get("document_url") == doc_url:
                    evidence_doc = cd["accession"]
                    break
        slot = accessions.index(evidence_doc) + 1 if evidence_doc in accessions else None
        if slot is None:
            skipped_evidence += 1
        record = {
            "question_id": row["question_id"],
            "returned_accessions": accessions,
            "target_accession": row["asked_year_filing"]["accession"],
            "evidence_proxy_rank": slot,
            "period": row["asked_fiscal_year"],
            "cutoff": row["asked_fiscal_period_end"],
        }
        records.append(record)
        relation[record["question_id"]] = row["asked_year_relation"]

    # V2 / V3 / V4, evaluated before any metric.
    texts = {row["question_id"]: row["question"] for row in rows}
    v2 = all(texts[r["question_id"]].strip() for r in records)
    v3 = all(
        r["returned_accessions"]
        and r["target_accession"] in r["returned_accessions"]
        and r["cutoff"]
        and all(docs[a]["period_year"] is not None and docs[a]["availability_time"] for a in r["returned_accessions"])
        for r in records
    )
    older = [r for r in records if relation[r["question_id"]] == "older"]
    newest = [r for r in records if relation[r["question_id"]] == "latest"]
    v4 = len(older) >= 15 and len(newest) >= 15
    if not (v2 and v3 and v4):
        payload = {"void": True, "v2_text": v2, "v3_fields": v3, "v4_subgroups": v4,
                   "population": len(records), "asked_older": len(older), "asked_latest": len(newest)}
        OUT_SEAL.write_text(json.dumps(payload, indent=2) + "\n")
        print("VOID", hashlib.sha256(OUT_SEAL.read_bytes()).hexdigest())
        return 0

    base_orders = common.baseline_orders(records)
    orders = {r["question_id"]: mechanisms.m1_candidate_vote(r, docs, texts[r["question_id"]]) for r in records}

    base = common.score(records, base_orders)
    after = common.score(records, orders)
    delta = common.compare(base, after)

    def subset(recs):
        b = common.score(recs, base_orders)
        a = common.score(recs, orders)
        return {"questions": len(recs), "baseline": b, "after": a, "delta_pp": common.compare(b, a)}

    fixed, broken, still = [], [], []
    for r in records:
        qid = r["question_id"]
        acc = r["returned_accessions"]
        was = common.target_position(base_orders[qid], acc, r["target_accession"])
        now = common.target_position(orders[qid], acc, r["target_accession"])
        if was != 1 and now == 1:
            fixed.append(qid)
        elif was == 1 and now != 1:
            broken.append(qid)
        elif was != 1:
            still.append(qid)

    flips = {}
    for k in (1, 5):
        gained, lost = [], []
        for r in records:
            qid = r["question_id"]
            slot = common.evidence_slot(r)
            if slot is None:
                continue
            was = base_orders[qid].index(slot) < k
            now = orders[qid].index(slot) < k
            if not was and now:
                gained.append(qid)
            elif was and not now:
                lost.append(qid)
        flips[f"@{k}"] = {"gained_ids": sorted(gained), "lost_ids": sorted(lost)}

    decision = {
        "document@1_whole": delta["document@1"] >= THRESHOLDS["document@1_whole"],
        "document@1_asked_older": subset(older)["delta_pp"]["document@1"] >= THRESHOLDS["document@1_asked_older"],
        "evidence_proxy@1": delta["evidence_proxy@1"] >= THRESHOLDS["evidence_proxy@1"],
        "evidence_proxy@5": delta["evidence_proxy@5"] >= THRESHOLDS["evidence_proxy@5"],
        "broken": len(broken) <= THRESHOLDS["broken_max"],
    }

    payload = {
        "record": "ATL-TEMP-001",
        "rule": "M1 candidate_vote, frozen",
        "parse_version": tc.PARSE_VERSION,
        "mechanisms_sha256": hashlib.sha256((HERE / "mechanisms.py").read_bytes()).hexdigest(),
        "temporal_common_sha256": hashlib.sha256((HERE / "temporal_common.py").read_bytes()).hexdigest(),
        "sealed_commit": SEAL_COMMIT,
        "sealed_path": SEALED_PATH,
        "population": len(records),
        "checks": {"v2_text": v2, "v3_fields": v3, "v4_subgroups": v4},
        "subgroup_sizes": {"older": len(older), "latest": len(newest)},
        "evidence_slot_missing": skipped_evidence,
        "baseline": base,
        "after": after,
        "delta_pp": delta,
        "asked_older": subset(older),
        "asked_latest": subset(newest),
        "document@1_fixed": len(fixed),
        "document@1_broken": len(broken),
        "document@1_still_wrong": len(still),
        "fixed_ids": sorted(fixed),
        "broken_ids": sorted(broken),
        "still_wrong_ids": sorted(still),
        "evidence_flips": flips,
        "thresholds": THRESHOLDS,
        "criteria_met": decision,
        "decision": "ACCEPT" if all(decision.values()) else "REJECT",
    }
    OUT_FULL.parent.mkdir(parents=True, exist_ok=True)
    OUT_FULL.write_text(json.dumps(payload, indent=2) + "\n")

    sealed = {
        "record": "ATL-TEMP-001",
        "rule": "M1 candidate_vote, frozen",
        "sealed_commit": SEAL_COMMIT,
        "population": len(records),
        "subgroup_sizes": {"older": len(older), "latest": len(newest)},
        "baseline": {k: base[k] for k in ("document@1", "mrr", "evidence_proxy@1", "evidence_proxy@5")},
        "after": {k: after[k] for k in ("document@1", "mrr", "evidence_proxy@1", "evidence_proxy@5")},
        "delta_pp": {k: delta[k] for k in ("document@1", "mrr", "evidence_proxy@1", "evidence_proxy@5")},
        "asked_older_delta_pp": {
            "document@1": subset(older)["delta_pp"]["document@1"],
            "evidence_proxy@1": subset(older)["delta_pp"]["evidence_proxy@1"],
            "evidence_proxy@5": subset(older)["delta_pp"]["evidence_proxy@5"],
        },
        "fixed": len(fixed),
        "broken": len(broken),
        "still_wrong": len(still),
        "thresholds": THRESHOLDS,
        "criteria_met": decision,
        "decision": payload["decision"],
        "ids": {"fixed": sorted(fixed), "broken": sorted(broken), "still_wrong": sorted(still)},
        "evidence_flips": flips,
    }
    OUT_SEAL.write_text(json.dumps(sealed, indent=2) + "\n")

    print("FULL", OUT_FULL, OUT_FULL.stat().st_size)
    print("SEAL", OUT_SEAL, OUT_SEAL.stat().st_size, hashlib.sha256(OUT_SEAL.read_bytes()).hexdigest())
    print("CHECKS", v2, v3, v4, "rows", len(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
