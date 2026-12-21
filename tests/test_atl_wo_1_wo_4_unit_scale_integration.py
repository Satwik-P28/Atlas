"""ATL-WO-1/WO-4 R6 unit-scale amendment acceptance tests.

These tests exercise the production API/metric-store paths, WO-1 debt/EV
metadata, and the bounded research paths. They are written to run against the
pre-amendment WO-4 head as well as the amended head so fail-before evidence is
an assertion failure, not a collection or import error.
"""

from __future__ import annotations

import copy
import json
from decimal import Decimal
from pathlib import Path

import pytest

import test_atl_wo_1_debt as wo1
import test_atl_wo_4_units as wo4
import test_footnote_evidence as fn
from atlas.core.units import (
    UnitKind,
    declared_unit_scale,
    parse_unit,
    same_unit_and_scale,
)
from atlas.finance.derived_units import parse_strict_unit
from atlas.research.certificate import build_certificate, fingerprint
from atlas.research.certificate_verify import (
    TrustedEvidence,
    VerificationLevel,
    _snapshot_scale_currency,
    build_source_manifest,
    verify_payload,
)
from atlas.research.financial_answers import FinancialAnswerEngine
from atlas.research.table_cells import Cell, assess_footnotes, detect_scale
from atlas.research.table_geometry import parse_tables
from atlas.storage.db import Database
from atlas.terminal import metric_store

ROOT = Path(__file__).resolve().parents[1]


def _move_unit(facts: dict, element: str, new_unit: str) -> None:
    element_facts = facts["facts"]["us-gaap"][element]
    observations = next(iter(element_facts["units"].values()))
    element_facts["units"] = {new_unit: observations}


def _wo1_case(tmp_path: Path, base_case: str, key: str, mutate, *,
              bar_currency: str | None = None) -> dict:
    ctx = wo1._modified_case(tmp_path, base_case, key, mutate)
    if bar_currency is not None:
        db = Database(ctx["path"], create=False)
        try:
            db.execute("UPDATE bar SET currency = ?", (bar_currency,))
        finally:
            db.close()
    return ctx


def _wo1_metrics(ctx: dict) -> dict:
    return wo4._metrics(ctx, ctx["issuer_id"])


def _metric(data: dict, key: str) -> dict:
    value = data["metrics"].get(key)
    assert isinstance(value, dict), (key, data["metrics"].keys())
    return value


def _cell(**overrides) -> Cell:
    base = dict(
        document_id="DOC-1", accession="A-1", table_id="T-1", unit_id="U-1",
        section_path="", table_caption=None, row=1, column=2, row_label="Revenue",
        column_label="2023", period="2023", currency="USD", unit="USD", scale=6,
        sign_convention="plain", raw="100", value="100", statement_family="income",
        entity_scope="consolidated", source_sha256="s",
        statement_title="CONSOLIDATED STATEMENTS OF INCOME",
    )
    base.update(overrides)
    return Cell(**base)


# ---------------------------------------------------------------- parser parity
def test_parser_shared_grammar_aliases_and_000s_regression():
    pairs = [
        ("USD thousand", "USD thousands", 3, "USD thousand"),
        ("USD 000", "usd 000", 3, "USD thousand"),
        ("$USD thousand", "USD 000", 3, "USD thousand"),
        ("USD million", "USD millions", 6, "USD million"),
        ("USD mm", "usd MM", 6, "USD million"),
        ("$USD mm", "USD million", 6, "USD million"),
        ("USD billion", "USD billions", 9, "USD billion"),
        ("USD bn", "$usd BN", 9, "USD billion"),
        ("USD trillion", "USD trillions", 12, "USD trillion"),
        ("$USD TRILLION", "USD trillions", 12, "USD trillion"),
    ]
    for left, right, scale, canonical in pairs:
        parsed_left = parse_strict_unit(left)
        parsed_right = parse_strict_unit(right)
        assert parsed_left.valid and parsed_right.valid, (left, right)
        assert (parsed_left.scale, parsed_right.scale) == (scale, scale), (left, right)
        assert parsed_left.canonical == parsed_right.canonical == canonical
        assert parse_unit(left).kind is UnitKind.MONETARY
        assert declared_unit_scale(left) == scale
        assert same_unit_and_scale(left, right) is True, (left, right)

    for raw in ("$USD", "$ USD", " USD ", "usd", "USD"):
        parsed = parse_strict_unit(raw)
        assert parsed.valid and parsed.currency == "USD" and parsed.scale == 0, raw
        assert parsed.canonical == "USD", raw

    assert parse_strict_unit("USD 000s").valid is False


def test_general_and_wo1_parser_reject_usd_000s_while_strict_parser_also_rejects():
    # Fail-before row: on the pre-change base parse_unit("USD 000s") returns
    # monetary USD at scale 0 (1000**0) while parse_strict_unit already rejects it.
    parsed_general = parse_unit("USD 000s")
    assert parsed_general.kind is UnitKind.UNKNOWN, parsed_general
    assert declared_unit_scale("USD 000s") is None
    assert same_unit_and_scale("USD 000s", "USD") is False
    # Positive control: WO-4 strict parser rejected this before and after the change.
    assert parse_strict_unit("USD 000s").valid is False


def test_synonym_positive_controls_canonical_output_and_raw_source_units(tmp_path):
    cases = [
        ("USD thousand", "USD thousands", "USD thousand"),
        ("USD 000", "usd 000", "USD thousand"),
        ("$USD thousand", "USD 000", "USD thousand"),
        ("USD million", "USD mm", "USD million"),
        ("USD millions", "usd MM", "USD million"),
        ("$ USD  MILLIONS", "$USD millions", "USD million"),
        ("USD billion", "USD bn", "USD billion"),
        ("$usd BN", "USD billions", "USD billion"),
        ("USD trillion", "USD trillions", "USD trillion"),
        ("$USD TRILLION", "USD trillions", "USD trillion"),
    ]
    for index, (left, right, canonical) in enumerate(cases):
        env = wo4._setup(
            tmp_path, "positive_usd", tag=f"syn-{index}",
            extra_overrides={
                "operating_cash_flow": {"value": "150", "unit": left},
                "capex": {"value": "50", "unit": right},
            },
        )
        data = wo4._metrics(env)
        fcf = _metric(data, "free_cash_flow")
        assert fcf["status"] == "derived", (left, right, fcf)
        assert fcf["value"] == pytest.approx(100.0), (left, right, fcf)
        assert fcf["unit"] == canonical, (left, right, fcf)
        # Source/reported facts keep their raw unit text exactly.
        assert _metric(data, "operating_cash_flow")["unit"] == left
        assert _metric(data, "capex")["unit"] == right


@pytest.mark.parametrize(
    "left,right,kind",
    [
        ("USD thousand", "USD million", "scale"),
        ("USD million", "USD billion", "scale"),
        ("USD billion", "USD trillion", "scale"),
        ("USD", "USD thousand", "scale"),
        ("USD", "USD million", "scale"),
        ("USD", "USD billion", "scale"),
        ("USD", "USD trillion", "scale"),
        ("USD mm", "EUR million", "currency"),
        ("USD trillions", "USD billion", "scale"),
    ],
)
def test_synonym_cross_scale_and_currency_refusals(tmp_path, left, right, kind):
    env = wo4._setup(
        tmp_path, "positive_usd", tag=f"cross-{kind}-{left}-{right}".replace(" ", "_"),
        extra_overrides={
            "operating_cash_flow": {"value": "150", "unit": left},
            "capex": {"value": "50", "unit": right},
        },
    )
    data = wo4._metrics(env)
    fcf = _metric(data, "free_cash_flow")
    assert fcf["status"] == "missing"
    assert fcf["value"] is None and fcf["unit"] is None
    assert fcf["reason_code"] == "unit_mismatch"
    assert fcf["mismatch_kind"] == kind, (left, right, fcf)
    assert [item["key"] for item in fcf["mismatch_inputs"]] == [
        "operating_cash_flow", "capex",
    ]
    expected_capex_currency = parse_strict_unit(right).currency
    for item in fcf["mismatch_inputs"]:
        assert set(item) == {"key", "unit", "currency"}
        expected_currency = ("USD" if item["key"] == "operating_cash_flow"
                             else expected_capex_currency)
        assert item["currency"] == expected_currency, (item, right)


# ------------------------------------------------------------ WO-4 scale cases
def test_mm_fcf_positive_and_mm_vs_usd_scale_refusal(tmp_path):
    positive = wo4._setup(
        tmp_path, "positive_usd", tag="mm-positive",
        extra_overrides={
            "operating_cash_flow": {"value": "150", "unit": "USD mm"},
            "capex": {"value": "50", "unit": "USD million"},
        },
    )
    fcf = _metric(wo4._metrics(positive), "free_cash_flow")
    assert fcf["status"] == "derived" and fcf["value"] == pytest.approx(100.0)
    assert fcf["unit"] == "USD million"
    assert fcf["mismatch_kind"] is None and fcf["mismatch_inputs"] is None

    refusal = wo4._setup(
        tmp_path, "positive_usd", tag="mm-vs-usd",
        extra_overrides={
            "operating_cash_flow": {"value": "150", "unit": "USD mm"},
            "capex": {"value": "50", "unit": "USD"},
        },
    )
    data = wo4._metrics(refusal)
    fcf = _metric(data, "free_cash_flow")
    assert fcf["status"] == "missing" and fcf["value"] is None
    assert fcf["reason_code"] == "unit_mismatch"
    assert fcf["mismatch_kind"] == "scale", fcf
    assert [item["key"] for item in fcf["mismatch_inputs"]] == [
        "operating_cash_flow", "capex",
    ]
    assert [(item["unit"], item["currency"]) for item in fcf["mismatch_inputs"]] == [
        ("USD mm", "USD"), ("USD", "USD"),
    ]
    yield_metric = _metric(data, "fcf_yield")
    assert yield_metric["reason_code"] == "unit_mismatch"
    assert yield_metric["mismatch_kind"] == "scale"
    assert yield_metric["mismatch_inputs"] is None
    assert {"key": "free_cash_flow", "reason_code": "unit_mismatch"} in yield_metric["missing_inputs"]


@pytest.mark.parametrize(
    "bad_unit,currency",
    [
        (None, None), ("", None), ("USD crore", "USD"), ("USD m", "USD"),
        ("USD mn", "USD"), ("USD 0000", "USD"), ("USD millions extra", "USD"),
        ("USD 000 000", "USD"), ("USDmm", None), ("USD-mm", None),
        ("US", None), ("USDD", None), ("USD/million", "USD"),
        ("USD/shares extra", "USD"), ("$$USD", None), ("$ $USD", None),
        ("$USD$", None), ("USD$", None), ("USD $", "USD"), ("$", None),
        ("$-USD", None), ("$100", None), ("USD $100", "USD"),
        ("USD 000s", "USD"),
    ],
)
def test_terminal_unknown_and_malformed_units_fail_closed(tmp_path, bad_unit, currency):
    env = wo4._setup(
        tmp_path, "positive_usd", tag=f"bad-unit-{abs(hash(str(bad_unit)))}",
        extra_overrides={"gross_profit": {"value": "400", "unit": bad_unit}},
    )
    data = wo4._metrics(env)
    margin = _metric(data, "gross_margin")
    assert margin["status"] == "missing" and margin["value"] is None and margin["unit"] is None
    assert margin["reason_code"] == "unit_mismatch"
    assert margin["mismatch_kind"] == "unknown_unit", (bad_unit, margin)
    assert [item["key"] for item in margin["mismatch_inputs"]] == [
        "gross_profit", "revenue",
    ]
    gross = next(item for item in margin["mismatch_inputs"] if item["key"] == "gross_profit")
    assert set(gross) == {"key", "unit", "currency"}
    assert gross["currency"] == currency, (bad_unit, gross)


# ---------------------------------------------------- WO-1 debt/EV integration
def test_wo1_mm_debt_positive_and_trillion_refusal_and_parity(tmp_path):
    def units_mm(facts: dict) -> None:
        _move_unit(facts, "LongTermDebtNoncurrent", "USD mm")
        _move_unit(facts, "LongTermDebtCurrent", "USD million")

    positive = _metric(
        _wo1_metrics(_wo1_case(tmp_path, "disjoint", "mm-debt", units_mm)),
        "total_debt",
    )
    assert positive["status"] == "derived"
    assert positive["value"] == pytest.approx(400.0)
    assert positive["unit"] == "USD million"
    assert positive["mismatch_kind"] is None and positive["mismatch_inputs"] is None

    def units_trillion_mismatch(facts: dict) -> None:
        _move_unit(facts, "LongTermDebtNoncurrent", "USD trillions")
        _move_unit(facts, "LongTermDebtCurrent", "USD")

    data = _wo1_metrics(_wo1_case(
        tmp_path, "disjoint", "trillion-debt-refusal", units_trillion_mismatch,
    ))
    for key in ("derived_total_debt", "total_debt", "ev", "ev_revenue"):
        entry = _metric(data, key)
        assert entry["status"] == "missing", (key, entry)
        assert entry["value"] is None and entry["unit"] is None, (key, entry)
        assert entry["reason_code"] == "unit_mismatch", (key, entry)
        assert entry["mismatch_kind"] == "scale", (key, entry)
        assert "mismatch_kind" in entry and "mismatch_inputs" in entry
    total = _metric(data, "total_debt")
    assert [item["key"] for item in total["mismatch_inputs"]] == [
        "long_term_debt", "short_term_debt",
    ]
    assert [(item["unit"], item["currency"]) for item in total["mismatch_inputs"]] == [
        ("USD trillions", "USD"), ("USD", "USD"),
    ]
    ev = _metric(data, "ev")
    assert ev["mismatch_inputs"] is None
    assert {"key": "total_debt", "reason_code": "unit_mismatch"} in ev["missing_inputs"]

    # WO-4 refuses trillion-vs-plain at scale on the same shared parser.
    fcf_data = wo4._metrics(wo4._setup(
        tmp_path, "positive_usd", tag="trillion-fcf-refusal",
        extra_overrides={
            "operating_cash_flow": {"value": "150", "unit": "USD trillion"},
            "capex": {"value": "50", "unit": "USD"},
        },
    ))
    fcf = _metric(fcf_data, "free_cash_flow")
    assert fcf["reason_code"] == "unit_mismatch" and fcf["mismatch_kind"] == "scale"
    assert _metric(fcf_data, "fcf_yield")["mismatch_kind"] == "scale"


def test_wo1_trillion_positive_canonical_debt_and_ev(tmp_path):
    def units_trillion_positive(facts: dict) -> None:
        _move_unit(facts, "LongTermDebtNoncurrent", "USD trillion")
        _move_unit(facts, "LongTermDebtCurrent", "USD trillions")
        _move_unit(facts, "CashAndCashEquivalentsAtCarryingValue", "USD trillions")
        _move_unit(facts, "Revenues", "USD trillions")

    ctx = _wo1_case(
        tmp_path, "disjoint", "trillion-positive", units_trillion_positive,
        bar_currency="USD trillions",
    )
    metrics = _wo1_metrics(ctx)["metrics"]
    assert metrics["long_term_debt"]["unit"] == "USD trillion"
    assert metrics["short_term_debt"]["unit"] == "USD trillions"
    for key in ("derived_total_debt", "total_debt"):
        assert metrics[key]["status"] == "derived"
        assert metrics[key]["value"] == pytest.approx(400.0)
        assert metrics[key]["unit"] == "USD trillion", (key, metrics[key])
        assert metrics[key]["mismatch_kind"] is None
        assert metrics[key]["mismatch_inputs"] is None
    assert metrics["ev"]["status"] == "derived"
    assert metrics["ev"]["value"] == pytest.approx(1300.0)
    assert metrics["ev"]["unit"] == "USD trillion"
    assert metrics["ev"]["mismatch_kind"] is None and metrics["ev"]["mismatch_inputs"] is None
    assert metrics["ev_revenue"]["status"] == "derived"
    assert metrics["ev_revenue"]["mismatch_kind"] is None
    assert metrics["ev_revenue"]["mismatch_inputs"] is None


def test_wo1_metadata_five_keys_ordered_inputs_and_q6_missing_inputs(tmp_path):
    # Direct EV currency mismatch: all three present inputs, WO-1 empty inputs preserved.
    def cash_eur(facts: dict) -> None:
        _move_unit(facts, "CashAndCashEquivalentsAtCarryingValue", "EUR")

    data = _wo1_metrics(_wo1_case(tmp_path, "reported_total", "ev-currency", cash_eur))
    ev = _metric(data, "ev")
    assert ev["status"] == "missing" and ev["value"] is None and ev["unit"] is None
    assert ev["reason_code"] == "unit_mismatch"
    assert ev["mismatch_kind"] == "currency"
    assert ev["inputs"] == []
    assert [item["key"] for item in ev["mismatch_inputs"]] == [
        "total_debt", "cash_and_equivalents", "market_cap",
    ]
    assert [(item["unit"], item["currency"]) for item in ev["mismatch_inputs"]] == [
        ("USD", "USD"), ("EUR", "EUR"), ("USD", "USD"),
    ]
    assert ev["missing_inputs"] == [
        {"key": "total_debt", "reason_code": "unit_mismatch"},
        {"key": "cash_and_equivalents", "reason_code": "unit_mismatch"},
    ]
    ev_revenue = _metric(data, "ev_revenue")
    assert ev_revenue["reason_code"] == "unit_mismatch"
    assert ev_revenue["mismatch_kind"] == "currency"
    assert ev_revenue["mismatch_inputs"] is None
    assert ev_revenue["inputs"] == []

    # Direct EV/revenue currency mismatch: ev stays numeric, missing_inputs adds only revenue.
    def revenue_eur(facts: dict) -> None:
        _move_unit(facts, "Revenues", "EUR")

    data2 = _wo1_metrics(_wo1_case(tmp_path, "reported_total", "evrev-currency", revenue_eur))
    ev2 = _metric(data2, "ev")
    assert ev2["status"] == "derived" and ev2["value"] == pytest.approx(1300.0)
    assert "mismatch_kind" in ev2 and ev2["mismatch_kind"] is None
    assert "mismatch_inputs" in ev2 and ev2["mismatch_inputs"] is None
    ev_rev = _metric(data2, "ev_revenue")
    assert ev_rev["status"] == "missing" and ev_rev["value"] is None
    assert ev_rev["reason_code"] == "unit_mismatch"
    assert ev_rev["mismatch_kind"] == "currency"
    assert [item["key"] for item in ev_rev["mismatch_inputs"]] == ["ev", "revenue"]
    assert [(item["unit"], item["currency"]) for item in ev_rev["mismatch_inputs"]] == [
        ("USD", "USD"), ("EUR", "EUR"),
    ]
    assert ev_rev["missing_inputs"] == [{"key": "revenue", "reason_code": "unit_mismatch"}]
    assert ev_rev["inputs"] == []

    # Q4: both fields exist on all five WO-1 keys, including null/non-mismatch.
    clean = _wo1_metrics(_wo1_case(tmp_path, "reported_total", "wo1-clean", lambda _facts: None))
    for key in (
        "reported_total_debt", "derived_total_debt", "total_debt", "ev", "ev_revenue",
    ):
        assert "mismatch_kind" in _metric(clean, key), key
        assert "mismatch_inputs" in _metric(clean, key), key
        assert _metric(clean, key)["mismatch_kind"] is None, (key, _metric(clean, key))
        assert _metric(clean, key)["mismatch_inputs"] is None, (key, _metric(clean, key))
    for key in ("reported_total_debt", "derived_total_debt", "total_debt", "ev", "ev_revenue"):
        assert "mismatch_kind" in _metric(data2, key), key
        assert "mismatch_inputs" in _metric(data2, key), key


@pytest.mark.parametrize(
    "long_unit,short_unit,long_currency,short_currency",
    [
        ("USD 000s", "USD crore", "USD", "USD"),
        ("$$USD", "USD-mm", None, None),
        ("USD 000 000", "USDD", "USD", None),
    ],
)
def test_wo1_malformed_token_fail_closed_and_currency_metadata(
    tmp_path, long_unit, short_unit, long_currency, short_currency,
):
    env = wo4._setup(
        tmp_path, "wo1_compat", tag=f"wo1-bad-{abs(hash(long_unit))}",
        extra_overrides={
            "long_term_debt": {"value": "100", "unit": long_unit},
            "short_term_debt": {"value": "50", "unit": short_unit},
        },
    )
    data = wo4._metrics(env)
    # Reported source facts keep raw unit text exactly.
    assert _metric(data, "long_term_debt")["unit"] == long_unit
    assert _metric(data, "short_term_debt")["unit"] == short_unit
    for key in ("derived_total_debt", "total_debt", "ev", "ev_revenue"):
        entry = _metric(data, key)
        assert entry["status"] == "missing", (key, long_unit, short_unit, entry)
        assert entry["value"] is None and entry["unit"] is None
        assert entry["reason_code"] == "unit_mismatch"
        assert entry["mismatch_kind"] == "unknown_unit", (key, entry)
        assert "mismatch_kind" in entry and "mismatch_inputs" in entry
    total = _metric(data, "total_debt")
    assert [item["key"] for item in total["mismatch_inputs"]] == [
        "long_term_debt", "short_term_debt",
    ]
    assert [(item["unit"], item["currency"]) for item in total["mismatch_inputs"]] == [
        (long_unit, long_currency), (short_unit, short_currency),
    ]
    ev = _metric(data, "ev")
    assert ev["mismatch_inputs"] is None
    assert {"key": "total_debt", "reason_code": "unit_mismatch"} in ev["missing_inputs"]
    assert _metric(data, "ev_revenue")["mismatch_inputs"] is None


# --------------------------------------------------------- cache revision Q3
def test_metric_store_unit_scale_revision_rejects_pre_amendment_v4(tmp_path):
    revision = getattr(metric_store, "UNIT_SCALE_SEMANTICS_REVISION", None)
    assert isinstance(revision, str) and revision, (
        "metric store must expose an independent unit-scale semantics revision"
    )
    assert metric_store.MODEL_VERSION == "atlas.materialized_metrics.v4"

    env = wo4._setup(tmp_path, "cache_margin")
    first = wo4._metrics(env)
    assert _metric(first, "gross_margin")["reason_code"] == "unit_mismatch"
    assert first.get("unit_scale_semantics_revision") == revision

    db = Database(env["path"], create=False)
    try:
        rows = db.query("SELECT generation, payload_json FROM metric_snapshot WHERE model_version = ?",
                        (metric_store.MODEL_VERSION,))
        assert len(rows) == 1, rows
        current_generation = rows[0]["generation"]
        assert revision in current_generation, current_generation
        old_generation = current_generation.replace(f"|{revision}", "")
        assert old_generation != current_generation
        old_payload = json.dumps({
            "schema": "atlas.terminal.v1",
            "metrics": {"gross_margin": {"key": "gross_margin", "value": 0.4, "unit": "fraction"}},
            "missing": [],
        })
        db.execute(
            "UPDATE metric_snapshot SET generation = ?, payload_json = ? "
            "WHERE model_version = ?",
            (old_generation, old_payload, metric_store.MODEL_VERSION),
        )
    finally:
        db.close()

    warm = wo4._metrics(env)
    margin = _metric(warm, "gross_margin")
    assert margin["value"] is None and margin["reason_code"] == "unit_mismatch", margin
    assert warm == first

    db = Database(env["path"], create=False)
    try:
        row = db.query_one(
            "SELECT generation, payload_json FROM metric_snapshot WHERE model_version = ?",
            (metric_store.MODEL_VERSION,),
        )
        assert row is not None
        assert revision in row["generation"], row
        stored = json.loads(row["payload_json"])
        assert stored.get("unit_scale_semantics_revision") == revision
        # A snapshot with the current revision is reused rather than recomputed.
        stored["reuse_marker"] = True
        db.execute(
            "UPDATE metric_snapshot SET payload_json = ? WHERE model_version = ?",
            (json.dumps(stored, sort_keys=True), metric_store.MODEL_VERSION),
        )
    finally:
        db.close()

    reused = wo4._metrics(env)
    assert reused.get("reuse_marker") is True


# ------------------------------------------- research answer/table/cert/geometry
@pytest.mark.parametrize(
    "unit_text,scale",
    [
        ("($ in millions)", 6),
        ("(USD millions)", 6),
        ("(USD mm)", 6),
        ("(USD bn)", 9),
        ("(USD 000)", 3),
        ("(USD trillions)", 12),
    ],
)
def test_research_answer_shared_scale_parser_and_conversion(tmp_path, unit_text, scale):
    db, _html = fn._ingest(
        unit_text=unit_text, path=tmp_path / f"answer-{scale}.db",
    )
    cell, _binding, answer = fn._answer(db)
    assert cell.status == "verified", cell.reason
    assert cell.scale == scale and cell.currency == "USD"
    assert answer["outcome"] == "answered", answer
    assert answer.get("reason") is None, answer
    assert answer["unit"] == {"kind": "USD", "scale": scale}
    assert answer["economic_amount"] == str(Decimal("21690") * (Decimal(10) ** scale))
    assert answer["evidence"]["scale"] == scale
    assert answer["inputs"][0]["currency"] == "USD"


def test_research_detect_scale_aliases_plurals_and_unsupported():
    for text, scale, currency in [
        ("(In millions)", 6, None),
        ("USD mm", 6, "USD"),
        ("USD millions", 6, "USD"),
        ("USD bn", 9, "USD"),
        ("USD billions", 9, "USD"),
        ("USD 000", 3, "USD"),
        ("USD trillions", 12, "USD"),
        ("$ USD  TRILLIONS", 12, "USD"),
    ]:
        assert detect_scale(text) == (scale, currency, "detected"), text
    assert detect_scale("USD crore") == (None, "USD", "scale_undetected")
    assert detect_scale("USD-mm") == (None, "USD", "scale_undetected")
    assert detect_scale("USD 000s") == (None, "USD", "scale_undetected")
    assert detect_scale("Revenue from ordinary operations") == (None, None, "scale_undetected")


def test_research_refusal_metadata_additive_and_unchanged_legacy_fields():
    engine = FinancialAnswerEngine.__new__(FinancialAnswerEngine)
    non_unit = engine._refuse("metric_not_found", metric="revenue")
    assert non_unit["outcome"] == "abstained"
    assert non_unit["reason"] == "metric_not_found"
    assert "mismatch_kind" in non_unit and non_unit["mismatch_kind"] is None

    unit = engine._refuse("unit_mismatch", mismatch_kind="scale", detail="x")
    assert unit["outcome"] == "abstained"
    assert unit["reason"] == "unit_mismatch"
    assert "mismatch_kind" in unit and unit["mismatch_kind"] == "scale"

    base = _cell()
    scale_problem = engine._require(
        [base], [_cell(scale=3, period="2022")], "2023", "2022",
    )
    assert scale_problem is not None
    assert scale_problem["outcome"] == "abstained"
    assert scale_problem["reason"] == "unit_mismatch"
    assert scale_problem["mismatch_kind"] == "scale"

    currency_problem = engine._require(
        [base], [_cell(currency="EUR", period="2022")], "2023", "2022",
    )
    assert currency_problem is not None
    assert currency_problem["outcome"] == "abstained"
    assert currency_problem["reason"] == "unit_mismatch"
    assert currency_problem["mismatch_kind"] == "currency"

    unsupported_problem = engine._require(
        [_cell(scale=7)], [_cell(scale=7, period="2022")], "2023", "2022",
    )
    assert unsupported_problem is not None
    assert unsupported_problem["outcome"] == "abstained"
    assert unsupported_problem["reason"] == "unit_mismatch"
    assert unsupported_problem["mismatch_kind"] == "unknown_unit"


def test_footnote_000s_and_certificate_reconstruction_positive_controls():
    # Regression/positive controls: these exact behaviors passed before the
    # amendment and must stay passing; they are not fail-before defects.
    content, missing, status, supported, reason = assess_footnotes(
        ["a"], {"a": "Amounts are stated in 000s"},
        scale=3, period="2023", currency="USD", row_label="Gross profit",
        entity_scope="consolidated", raw="21,690 (a)",
    )
    assert status == "resolved" and supported is True and reason is None
    assert [entry["marker"] for entry in content] == ["a"] and missing == []

    qualified = assess_footnotes(
        ["a"], {"a": "Amounts are stated in 000s"},
        scale=6, period="2023", currency="USD", row_label="Gross profit",
        entity_scope="consolidated", raw="21,690 (a)",
    )
    assert qualified[2] == "qualified" and qualified[3] is False

    units = [{"kind": "table", "caption": "(000s)", "body": None}]
    assert _snapshot_scale_currency(units, 0, [["Revenue", "100"], ["", ""]]) == (
        3, None, "detected",
    )


def test_certificate_reconstructs_footnote_000s_text_at_footnote_boundary():
    # R5 correction: footnote prose normalizes 000s to 000, while a caption that
    # tries to use 000s as part of a currency unit is still rejected.
    units_footnote = [
        {"kind": "paragraph", "caption": None, "body": "(a) Amounts are stated in 000s."},
        {"kind": "table", "caption": None, "body": None},
    ]
    assert _snapshot_scale_currency(units_footnote, 1, [["Revenue", "100"], ["", ""]]) == (
        3, None, "detected",
    )
    bad_caption = [{"kind": "table", "caption": "(USD 000s)", "body": None}]
    assert _snapshot_scale_currency(bad_caption, 0, [["Revenue", "100"], ["", ""]]) == (
        None, None, "scale_undetected",
    )


def test_certificate_snapshot_alias_and_trillion_scale_detection():
    for caption, scale, currency in [
        ("(USD mm)", 6, "USD"),
        ("(USD millions)", 6, "USD"),
        ("(USD bn)", 9, "USD"),
        ("(USD trillions)", 12, "USD"),
    ]:
        units = [{"kind": "table", "caption": caption, "body": None}]
        assert _snapshot_scale_currency(
            units, 0, [["Revenue", "100"], ["", ""]],
        ) == (scale, currency, "detected"), caption
    for caption in ("(USD 000s)", "(USD crore)", "(USD-mm)"):
        units = [{"kind": "table", "caption": caption, "body": None}]
        assert _snapshot_scale_currency(
            units, 0, [["Revenue", "100"], ["", ""]],
        ) == (None, None, "scale_undetected"), caption


def _build_certificate(tmp_path: Path, unit_text: str, tag: str):
    db, html = fn._ingest(unit_text=unit_text, path=tmp_path / f"cert-{tag}.db")
    cell, binding, answer = fn._answer(db)
    document = db.query_one(
        "SELECT sha256, primary_document_url, form_type FROM knowledge_document "
        "WHERE document_id = ?", (binding.document_id,),
    )
    certificate = build_certificate(
        research_question="What was synthetic gross profit?",
        answer=answer, bindings=[binding], cutoff=fn.CUTOFF,
        source_documents={binding.document_id: dict(document)},
        issuer_identity={"cik": "0000000001", "issuer_name": "Synthetic Footnote Fixture Corp"},
    )
    manifest = build_source_manifest(db, [binding], generated_at="2024-01-01T00:00:00Z")
    evidence = TrustedEvidence(manifest=manifest, snapshots={fn.ACCESSION: html})
    return cell, binding, answer, certificate, evidence


def _resign(payload: dict) -> dict:
    body = {key: value for key, value in payload.items() if key != "certificate_fingerprint"}
    payload["certificate_fingerprint"] = fingerprint(body)
    return payload


@pytest.mark.parametrize("unit_text,scale", [("(USD mm)", 6), ("(USD trillions)", 12)])
def test_certificate_alias_acceptance_and_rejection_cases(tmp_path, unit_text, scale):
    cell, binding, answer, certificate, evidence = _build_certificate(
        tmp_path, unit_text, tag=str(scale),
    )
    assert cell.scale == scale and answer["unit"] == {"kind": "USD", "scale": scale}
    genuine = verify_payload(certificate, evidence=evidence)
    assert genuine["level"] == VerificationLevel.SOURCE_VERIFIED.value, genuine["reasons"]

    # Incompatible source binding (different supported canonical scale) is rejected.
    incompatible = copy.deepcopy(certificate)
    incompatible["input_bindings"][0]["scale"] = 3 if scale != 3 else 6
    incompatible["result"]["unit"]["scale"] = incompatible["input_bindings"][0]["scale"]
    economic = int(Decimal(answer["value_exact"]) * (10 ** incompatible["result"]["unit"]["scale"]))
    incompatible["result"]["economic_amount"] = str(economic)
    incompatible = _resign(incompatible)
    rejected = verify_payload(incompatible, evidence=evidence)
    assert rejected["level"] == VerificationLevel.INVALID.value, rejected
    assert any("scale" in reason for reason in rejected["reasons"]), rejected["reasons"]

    # Unsupported binding exponent is rejected even by arithmetic-only verification.
    unsupported = copy.deepcopy(certificate)
    unsupported["input_bindings"][0]["scale"] = 7
    unsupported["result"]["unit"]["scale"] = 7
    unsupported["result"]["economic_amount"] = str(
        int(Decimal(answer["value_exact"]) * (10 ** 7))
    )
    unsupported = _resign(unsupported)
    arithmetic = verify_payload(unsupported)
    assert arithmetic["level"] == VerificationLevel.INVALID.value, arithmetic
    assert any("scale_present" in reason for reason in arithmetic["reasons"]), arithmetic["reasons"]

    # Tampered result scale without re-signing/binding consistency is rejected.
    tampered = copy.deepcopy(certificate)
    tampered["result"]["unit"]["scale"] = 9 if scale != 9 else 6
    tampered = _resign(tampered)
    assert verify_payload(tampered, evidence=evidence)["level"] == VerificationLevel.INVALID.value


def test_geometry_unit_row_detection_positive_aliases_plurals_and_negatives():
    def html(banner: str) -> str:
        return (
            "<html><body><p>CONSOLIDATED STATEMENTS OF INCOME</p>"
            f"<p>{banner}</p><table><tr><td></td><td>2023</td></tr>"
            "<tr><td>Revenue</td><td>1,000</td></tr></table></body></html>"
        )

    for banner, scale, currency in [
        ("(In thousands)", 3, None),
        ("(In millions)", 6, None),
        ("(USD thousands)", 3, "USD"),
        ("(USD mm)", 6, "USD"),
        ("(USD millions)", 6, "USD"),
        ("(USD bn)", 9, "USD"),
        ("(USD billions)", 9, "USD"),
        ("(USD 000)", 3, "USD"),
        ("(USD trillions)", 12, "USD"),
    ]:
        table = parse_tables(html(banner))[0]
        assert table.unit_basis == "detected", (banner, table.unit_basis)
        assert (table.scale, table.currency) == (scale, currency), banner

    # Ordinary prose that merely mentions a scale word is not a unit row/banner.
    ordinary = (
        "<html><body><p>CONSOLIDATED STATEMENTS OF INCOME</p>"
        "<p>We serve millions of customers.</p>"
        "<table><tr><td></td><td>2023</td></tr>"
        "<tr><td>Revenue</td><td>1,000</td></tr></table></body></html>"
    )
    table = parse_tables(ordinary)[0]
    assert table.unit_basis == "scale_undetected", (table.scale, table.unit_basis)
    assert table.scale is None

    malformed = (
        "<html><body><p>CONSOLIDATED STATEMENTS OF INCOME</p>"
        "<p>(USD 000s)</p><table><tr><td></td><td>2023</td></tr>"
        "<tr><td>Revenue</td><td>1,000</td></tr></table></body></html>"
    )
    table = parse_tables(malformed)[0]
    assert table.unit_basis == "scale_undetected"
    assert table.scale is None


def test_no_local_scale_parser_or_map_remains_outside_core_units():
    core = (ROOT / "src/atlas/core/units.py").read_text()
    derived = (ROOT / "src/atlas/finance/derived_units.py").read_text()
    cells = (ROOT / "src/atlas/research/table_cells.py").read_text()
    answers = (ROOT / "src/atlas/research/financial_answers.py").read_text()
    cert = (ROOT / "src/atlas/research/certificate_verify.py").read_text()
    geometry = (ROOT / "src/atlas/research/table_geometry.py").read_text()

    assert "SCALE_TABLE" in core and "def parse_canonical_unit" in core
    assert "parse_canonical_unit" in derived
    assert "_SCALE_SUFFIXES" not in derived and "_PURE_UNITS" not in derived

    assert "from ..core.units import" in cells
    for name in ("_UNIT_WORDS", "_NOTE_SCALE", "_SCALE_POWERS"):
        assert name not in cells, name
    assert "scale_exponents_in_text" in cells
    assert "apply_unit_scale" in answers and "from atlas.core.units import" in answers
    assert "_SCALE_POWERS" not in answers
    assert "verified * (10 ** cells[0].scale)" not in answers
    assert "from ..core.units import" in cert
    assert "scale_words" not in cert and "powers = {" not in cert
    assert "scale_exponents_in_text" in cert
    assert "from ..core.units import" in geometry
    assert "_UNIT_ROW" not in geometry
