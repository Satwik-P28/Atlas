"""Regression test for point 4 of the ATL-GT-001 final review.

Section 2 of the plan is scoped to the existing development corpus on the
committed 2024/2025 snapshot. It must not impose an older-year share on the
confirmation dataset or on any of its three splits, because section 2 of the
validation cohort specification and section 4.2 item 3 of the protocol fix one
latest-year period rule for all splits, including the development split.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EVALUATION = ROOT / "docs" / "evaluation"


def _normalise(text: str) -> str:
    return " ".join(text.split())


def _plan_section_2() -> str:
    plan = (EVALUATION / "ATL-GT-001-EVALUATION-DATA-PLAN.md").read_text(encoding="utf-8")
    start = plan.index("## 2. ")
    end = plan.find("\n## ", start + 1)
    return _normalise(plan[start:] if end == -1 else plan[start:end])


def test_older_year_share_does_not_apply_to_the_confirmation_dataset() -> None:
    section = _plan_section_2().lower()
    assert "older-year share applies only to" in section
    assert "does not apply to the confirmation dataset" in section
    assert "any of its three splits" in section


def test_plan_names_the_development_split_of_the_confirmation_dataset() -> None:
    section = _plan_section_2().lower()
    assert "development split (the first 50 eligible issuers, 300 items)" in section
    assert "the same latest-year period rule applies to all three splits" in section


def test_protocol_and_cohort_spec_keep_one_period_rule_for_all_splits() -> None:
    protocol = _normalise((EVALUATION / "ATL-GT-001-PROTOCOL.md").read_text(encoding="utf-8"))
    cohort = _normalise((EVALUATION / "ATL-GT-001-VALIDATION-COHORT.md").read_text(encoding="utf-8"))
    assert "One period rule for all splits: the latest year with printed and XBRL agreement" in protocol
    assert "The same rule applies to all three splits. There is no split-specific year." in cohort
