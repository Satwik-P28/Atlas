"""Canonical filing identity and point-in-time annual-report resolution.

The Phase 11.3 coverage step resolved a fiscal year to a filing by asking whether *either*
the period of report or the filing date fell in that calendar year, then kept the earliest.
For ``AMAZON_2017_10K`` that selects the 10-K **filed** in 2017, which reports fiscal 2016:
the question asks about a year the document does not cover. Phase 11.5 corrected this in an
experiment. This module is the application component the experiment was standing in for.

Two ideas carry the design:

**A filing's identity is not its fiscal year.** A 10-K has a fiscal year (the period it
reports), a calendar period end, a filing date, an acceptance timestamp, and an acquisition
time. They are different quantities, they can disagree, and a point-in-time answer depends
on the right one.

**A policy is not an implementation detail.** "Revenue as originally reported", "revenue as
known on 2019-06-30" and "revenue as last restated" are different questions with different
answers, and the resolver never substitutes one for another silently. Every result names
the policy it applied, and a policy that cannot be satisfied returns a typed refusal rather
than a plausible filing.

Fiscal-year labels are ambiguous in practice. A retailer with a January year-end may label
the period ending 1 February 2020 as fiscal 2019 (the *year it began*), while another labels
the period ending 31 January 2019 as fiscal 2019 (the *year it ended*). The resolver tries
the period-end-year reading first and falls back to the prior-year reading only when the
first finds nothing, records which reading it used, and refuses when the archive makes both
readings defensible.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Iterable, Mapping, Sequence

#: Base forms that report a fiscal year. Amendments (``/A``) are recognised separately and
#: never treated as a separate reporting period.
ANNUAL_FORMS = frozenset({"10-K", "20-F", "40-F"})

#: Policy names, in the order they are documented. ``as_of`` requires a cutoff.
POLICIES = ("as_reported", "latest_known", "as_of")

#: A 52/53-week year ends within a week of its nominal date; anything further is a
#: different period, not a rounding of the same one.
WEEK_TOLERANCE_DAYS = 7

#: How far into the following calendar year a January/February fiscal year may end and
#: still carry the prior year's label.
TRANSITION_DAYS = 62

STATES = ("resolved", "ambiguous", "unavailable")


def _iso(value: Any) -> str | None:
    if value is None or value == "":
        return None
    text = str(value)
    return text[:10]


def _date(value: Any) -> date | None:
    text = _iso(value)
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


@dataclass(frozen=True, slots=True)
class FiscalYearEnd:
    """A filer's fiscal year-end, as SEC submissions reports it (``fiscalYearEnd`` MMDD)."""

    month: int
    day: int

    def __post_init__(self) -> None:
        if not 1 <= self.month <= 12:
            raise ValueError(f"fiscal year-end month out of range: {self.month}")
        if not 1 <= self.day <= 31:
            raise ValueError(f"fiscal year-end day out of range: {self.day}")

    @classmethod
    def parse(cls, value: Any) -> "FiscalYearEnd | None":
        if value is None:
            return None
        if isinstance(value, FiscalYearEnd):
            return value
        digits = "".join(character for character in str(value) if character.isdigit())
        if len(digits) == 4:
            return cls(int(digits[:2]), int(digits[2:]))
        return None

    def to_dict(self) -> dict[str, int]:
        return {"month": self.month, "day": self.day}

    def nominal_end(self, year: int) -> date:
        try:
            return date(year, self.month, self.day)
        except ValueError:  # 31 February and friends: use the month's last valid day
            if self.month == 2 and self.day == 29:
                return date(year, 2, 28)
            raise

    @property
    def in_first_quarter(self) -> bool:
        return self.month <= 2


@dataclass(frozen=True, slots=True)
class FilingRef:
    """One filing, with every temporal field kept separate.

    ``period_of_report`` is the fiscal period end the filing reports (valid time),
    ``filed_date`` and ``acceptance_datetime`` are when it became public (knowledge time),
    and ``acquired_at`` is when Atlas recorded it. Only the first two may decide whether a
    point-in-time query can see the filing.
    """

    cik: str
    accession: str
    form: str
    period_of_report: str | None
    filed_date: str
    acceptance_datetime: str | None = None
    primary_document: str | None = None
    document_digest: str | None = None
    acquired_at: str | None = None
    amends: str | None = None
    is_xbrl: bool = False
    fiscal_year: int | None = None
    fiscal_period: str | None = None
    issues: tuple[str, ...] = ()

    @property
    def base_form(self) -> str:
        return self.form.strip().upper().split("/")[0].strip()

    @property
    def is_amendment(self) -> bool:
        return self.form.strip().upper().endswith("/A")

    @property
    def is_annual(self) -> bool:
        return self.base_form in ANNUAL_FORMS

    @property
    def period_end(self) -> date | None:
        return _date(self.period_of_report)

    @property
    def available_from(self) -> str:
        """The earliest timestamp at which this filing may be treated as public.

        ``acceptanceDateTime`` when SEC supplies it, otherwise the filing date at
        date precision. A caller comparing against a timestamp must compare dates, which
        is conservative in the direction of not leaking: a filing accepted at 16:02 is
        treated as available for the whole of its filing date, never earlier.
        """
        return (_iso(self.acceptance_datetime) or _iso(self.filed_date) or "")

    def to_dict(self) -> dict[str, Any]:
        return {
            "cik": self.cik,
            "accession": self.accession,
            "form": self.form,
            "base_form": self.base_form,
            "period_of_report": self.period_of_report,
            "filed_date": self.filed_date,
            "acceptance_datetime": self.acceptance_datetime,
            "primary_document": self.primary_document,
            "document_digest": self.document_digest,
            "acquired_at": self.acquired_at,
            "amends": self.amends,
            "is_amendment": self.is_amendment,
            "is_xbrl": self.is_xbrl,
            "fiscal_year": self.fiscal_year,
            "fiscal_period": self.fiscal_period,
            "available_from": self.available_from,
            "issues": list(self.issues),
        }

    @classmethod
    def from_row(cls, row: Mapping[str, Any], *, cik: str | None = None) -> "FilingRef | None":
        """Build a reference from any SEC submissions or stored-filing shape."""
        accession = row.get("accessionNumber") or row.get("accession_number") or row.get("accession")
        filed = row.get("filingDate") or row.get("filed_date") or row.get("filed")
        if not accession or not filed:
            return None
        issues: list[str] = []
        period = row.get("reportDate") or row.get("period_of_report") or row.get("end")
        if period and _date(period) is None:
            issues.append("unparsable_period_of_report")
        acceptance = row.get("acceptanceDateTime") or row.get("acceptance_datetime")
        if acceptance and _date(acceptance) is None:
            issues.append("unparsable_acceptance_datetime")
            acceptance = None
        return cls(
            cik=str(row.get("cik") or cik or ""),
            accession=str(accession),
            form=str(row.get("form") or row.get("form_type") or ""),
            period_of_report=_iso(period),
            filed_date=_iso(filed) or "",
            acceptance_datetime=_iso(acceptance),
            primary_document=row.get("primaryDocument") or row.get("primary_document"),
            document_digest=row.get("document_digest"),
            acquired_at=_iso(row.get("acquired_at")),
            amends=row.get("amends_accession") or row.get("amends"),
            is_xbrl=bool(row.get("isXBRL") or row.get("is_xbrl") or False),
            fiscal_year=_int(row.get("fy") if row.get("fy") is not None
                             else row.get("fiscal_year")),
            fiscal_period=(str(row.get("fp") or row.get("fiscal_period"))
                           if (row.get("fp") or row.get("fiscal_period")) else None),
            issues=tuple(issues),
        )


def fiscal_year_label(period_end: date, fiscal_year_end: FiscalYearEnd | None = None) -> int:
    """The fiscal year a period end most plausibly closes, under the period-end reading."""
    return period_end.year


def prior_year_label_applies(period_end: date, fiscal_year_end: FiscalYearEnd | None) -> bool:
    """Whether this period end may carry the *previous* calendar year's fiscal-year label.

    A January/February year-end can place the period end in the following calendar year:
    Target's fiscal 2019 ended 1 February 2020. Without the filer's own statement of which
    convention it uses, the only safe reading is "the label may be either", so the caller
    decides and the resolution records which reading was applied.
    """
    if fiscal_year_end is None or not fiscal_year_end.in_first_quarter:
        return False
    if period_end.month not in (1, 2):
        return False
    # The period closes shortly after the year-end that falls in its own calendar year:
    # fiscal 2019 for a 31 January year-end closes on 1 February 2020.
    return abs((period_end - fiscal_year_end.nominal_end(period_end.year)).days) <= TRANSITION_DAYS


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None and str(value).strip() else None
    except (TypeError, ValueError):
        return None


def _within_tolerance(period_end: date, nominal: date) -> bool:
    return abs((period_end - nominal).days) <= WEEK_TOLERANCE_DAYS


@dataclass(frozen=True, slots=True)
class Resolution:
    """The outcome of resolving a fiscal year to one annual report."""

    state: str
    code: str
    message: str
    fiscal_year: int
    policy: str
    selected: FilingRef | None = None
    candidates: tuple[FilingRef, ...] = ()
    cutoff: str | None = None
    label_convention: str = "period_end_year"
    label_source: str = "declared"
    detail: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.state not in STATES:
            raise ValueError(f"unknown resolution state {self.state!r}")
        if self.policy not in POLICIES:
            raise ValueError(f"unknown filing policy {self.policy!r}")
        if self.state == "resolved" and self.selected is None:
            raise ValueError("a resolved selection must carry the selected filing")
        if self.state != "resolved" and self.selected is not None:
            raise ValueError("only a resolved selection may carry a selected filing")

    @property
    def resolved(self) -> bool:
        return self.state == "resolved"

    @property
    def accession(self) -> str | None:
        return self.selected.accession if self.selected else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "code": self.code,
            "message": self.message,
            "fiscal_year": self.fiscal_year,
            "policy": self.policy,
            "cutoff": self.cutoff,
            "label_convention": self.label_convention,
            "label_source": self.label_source,
            "selected": self.selected.to_dict() if self.selected else None,
            "candidates": [candidate.to_dict() for candidate in self.candidates],
            "detail": dict(self.detail),
        }


def _sorted_by_time(items: Iterable[FilingRef]) -> list[FilingRef]:
    return sorted(items, key=lambda item: (item.filed_date, item.acceptance_datetime or "",
                                           item.accession))


def _matches(filing: FilingRef, fiscal_year: int, fiscal_year_end: FiscalYearEnd | None,
             convention: str, label_source: str = "declared") -> bool:
    period_end = filing.period_end
    if label_source == "declared" and filing.fiscal_year is not None:
        # The filer said which fiscal year the period closes. That label is authoritative:
        # it is the only way to tell a January year-end that ends fiscal 2019 in January
        # 2019 from one that ends fiscal 2019 in February 2020.
        return filing.fiscal_year == fiscal_year
    if period_end is None:
        return False
    if convention == "period_end_year":
        if period_end.year != fiscal_year:
            return False
        if fiscal_year_end is not None and prior_year_label_applies(period_end, fiscal_year_end):
            # The period end could belong to either label; the period-end reading is the
            # one requested, but the nominal year-end must still line up.
            return _within_tolerance(period_end, fiscal_year_end.nominal_end(fiscal_year))
        return True
    if convention == "prior_year":
        return prior_year_label_applies(period_end, fiscal_year_end) \
            and period_end.year - 1 == fiscal_year
    raise ValueError(f"unknown label convention {convention!r}")


def _distinct_periods(candidates: Sequence[FilingRef]) -> list[date]:
    ends: list[date] = []
    for candidate in candidates:
        end = candidate.period_end
        if end is None:
            continue
        if not any(abs((end - seen).days) <= WEEK_TOLERANCE_DAYS for seen in ends):
            ends.append(end)
    ends.sort()
    return ends


def select_annual(
    rows: Iterable[Mapping[str, Any] | FilingRef],
    fiscal_year: int,
    *,
    policy: str = "as_reported",
    cutoff: str | None = None,
    fiscal_year_end: FiscalYearEnd | str | None = None,
    label_convention: str = "auto",
    label_source: str = "declared",
    ambiguous_tie_break: str = "refuse",
) -> Resolution:
    """Resolve one fiscal year to one annual report under an explicit policy.

    ``as_reported`` prefers the original filing (no amendment) and refuses if only
    amendments are present, because the original numbers are not in the archive.
    ``latest_known`` takes the most recent filing for that fiscal year, including an
    amendment. ``as_of`` additionally hides anything that became public after ``cutoff`` —
    the point-in-time reading. Amending a filing never makes the amendment valid for a
    different fiscal year: an amendment is tied to the period it reports.
    """
    if policy not in POLICIES:
        raise ValueError(f"unknown filing policy {policy!r}")
    if label_source not in ("declared", "period_end"):
        raise ValueError(f"unknown label source {label_source!r}")
    if ambiguous_tie_break not in ("refuse", "earliest", "latest", "declared"):
        raise ValueError(f"unknown tie break {ambiguous_tie_break!r}")
    if policy == "as_of" and not cutoff:
        raise ValueError("the as_of policy needs an availability cutoff")
    fye = FiscalYearEnd.parse(fiscal_year_end)
    filings = [row if isinstance(row, FilingRef) else FilingRef.from_row(row)
               for row in rows]
    annual = [filing for filing in filings
              if filing is not None and filing.is_annual and filing.filed_date]
    if not annual:
        return Resolution("unavailable", "no_annual_filings",
                          "the archive holds no annual report for this issuer",
                          fiscal_year, policy, cutoff=cutoff, label_source=label_source)

    conventions = (["period_end_year", "prior_year"] if label_convention == "auto"
                   else [label_convention])
    used = conventions[0]
    candidates: list[FilingRef] = []
    for convention in conventions:
        candidates = [filing for filing in annual
                      if _matches(filing, fiscal_year, fye, convention, label_source)]
        used = convention
        if candidates:
            break
    if not candidates:
        return Resolution("unavailable", "no_filing_for_fiscal_year",
                          f"no annual report whose period of report is fiscal {fiscal_year}",
                          fiscal_year, policy, cutoff=cutoff, label_convention=used,
                          label_source=label_source, detail={"annual_filings": len(annual)})

    periods = _distinct_periods(candidates)
    if len(periods) > 1:
        # Two annual periods can share a calendar year when a filer changes its year-end or
        # when a January year-end puts the prior fiscal year's close in the same calendar
        # year as the next one's. Refusing is the default because either reading is
        # defensible; a caller that knows its convention states it explicitly.
        chosen_period = _tie_break(periods, candidates, fiscal_year, ambiguous_tie_break)
        if chosen_period is None:
            return Resolution("ambiguous", "multiple_periods",
                              "several distinct annual periods carry this fiscal-year label",
                              fiscal_year, policy, candidates=tuple(_sorted_by_time(candidates)),
                              cutoff=cutoff, label_convention=used, label_source=label_source,
                              detail={"period_ends": [end.isoformat() for end in periods],
                                      "tie_break": ambiguous_tie_break})
        candidates = [filing for filing in candidates
                      if filing.period_end is not None
                      and abs((filing.period_end - chosen_period).days) <= WEEK_TOLERANCE_DAYS]
        tie_note = chosen_period.isoformat()
    else:
        tie_note = None

    originals = [filing for filing in candidates if not filing.is_amendment]
    if policy == "as_reported" and not originals:
        return Resolution("unavailable", "amendments_only",
                          "only amendments are present; the as-reported filing is absent",
                          fiscal_year, policy, candidates=tuple(_sorted_by_time(candidates)),
                          cutoff=cutoff, label_convention=used, label_source=label_source)

    pool = originals if policy == "as_reported" else candidates
    if policy == "as_of":
        cutoff_date = _date(cutoff)
        if cutoff_date is None:
            raise ValueError(f"cutoff must be an ISO date: {cutoff!r}")
        pool = [filing for filing in pool if filing.available_from[:10] <= cutoff_date.isoformat()]
        if not pool:
            return Resolution("unavailable", "after_cutoff",
                              f"no annual report for fiscal {fiscal_year} was public by {cutoff}",
                              fiscal_year, policy, candidates=tuple(_sorted_by_time(candidates)),
                              cutoff=cutoff, label_convention=used, label_source=label_source)

    ordered = _sorted_by_time(pool)
    same_period = {filing.accession for filing in ordered}
    if len(same_period) > 1 and len(_distinct_periods(ordered)) == 1:
        # Two genuine filings for one period: keep the latest under latest_known/as_of,
        # but refuse under as_reported where "the original" is not identifiable.
        if policy == "as_reported":
            return Resolution("ambiguous", "multiple_originals",
                              "several unamended filings report the same fiscal year",
                              fiscal_year, policy, candidates=tuple(ordered),
                              cutoff=cutoff, label_convention=used, label_source=label_source)
    chosen = ordered[-1]
    detail: dict[str, Any] = {"considered": len(ordered), "available_from": chosen.available_from}
    if tie_note:
        detail["period_chosen_by"] = f"{ambiguous_tie_break}:{tie_note}"
    if chosen.is_amendment:
        detail["restated_by"] = chosen.accession
    issues = tuple(issue for filing in ordered for issue in filing.issues)
    if issues:
        detail["issues"] = sorted(set(issues))
    return Resolution("resolved", "resolved",
                      f"fiscal {fiscal_year} annual report under the {policy} policy",
                      fiscal_year, policy, selected=chosen, candidates=tuple(ordered),
                      cutoff=cutoff, label_convention=used, label_source=label_source,
                      detail=detail)


def _tie_break(periods: Sequence[date], candidates: Sequence[FilingRef], fiscal_year: int,
               rule: str) -> date | None:
    if rule == "earliest":
        return periods[0]
    if rule == "latest":
        return periods[-1]
    if rule == "declared":
        labeled = [filing for filing in candidates if filing.fiscal_year == fiscal_year]
        labeled_periods = _distinct_periods(labeled)
        return labeled_periods[0] if len(labeled_periods) == 1 else None
    return None


def is_available(filing: FilingRef, cutoff: str) -> bool:
    """Whether a filing may be used by a query whose information cutoff is ``cutoff``."""
    cutoff_date = _date(cutoff)
    if cutoff_date is None:
        raise ValueError(f"cutoff must be an ISO date: {cutoff!r}")
    return filing.available_from[:10] <= cutoff_date.isoformat()


def check_no_future(filings: Sequence[FilingRef], cutoff: str) -> list[FilingRef]:
    """The filings that violate the cutoff. Empty means the evidence is admissible."""
    return [filing for filing in filings if not is_available(filing, cutoff)]


def amendment_target(filing: FilingRef, annual: Sequence[FilingRef]) -> FilingRef | None:
    """The original filing an amendment amends, matched on form base and period.

    An amendment carries its own period of report; it supersedes the values of *that*
    period only. It cannot be attached to a different fiscal year merely because it is
    newer, which is what a naive "latest filing wins" rule would do.
    """
    if not filing.is_amendment:
        return None
    for candidate in annual:
        if candidate.accession == filing.accession or candidate.is_amendment:
            continue
        if candidate.base_form != filing.base_form:
            continue
        if candidate.period_of_report and candidate.period_of_report == filing.period_of_report:
            return candidate
    return None


def filings_from_submissions(payload: Mapping[str, Any],
                             *, cik: str | None = None) -> list[FilingRef]:
    """Flatten an SEC ``submissions`` payload (recent or archive shape) into references."""
    cik = str(payload.get("cik") or cik or "")
    out: list[FilingRef] = []
    recent = ((payload.get("filings") or {}).get("recent") or {})
    if recent.get("accessionNumber"):
        for index, accession in enumerate(recent["accessionNumber"]):
            if not accession:
                continue
            record = {key: (values[index] if isinstance(values, list) and index < len(values) else None)
                      for key, values in recent.items()}
            reference = FilingRef.from_row(record, cik=cik)
            if reference is not None:
                out.append(reference)
    elif payload.get("accessionNumber"):
        for index, accession in enumerate(payload["accessionNumber"]):
            if not accession:
                continue
            record = {key: (values[index] if isinstance(values, list) and index < len(values) else None)
                      for key, values in payload.items()}
            reference = FilingRef.from_row(record, cik=cik)
            if reference is not None:
                out.append(reference)
    return out


def filings_from_company_facts(payload: Mapping[str, Any],
                               *, cik: str | None = None) -> list[FilingRef]:
    """Filing references derived from a Company Facts payload, one per accession.

    Company Facts repeats prior-period values inside later filings: Amazon's FY2024 10-K
    carries the FY2023 balance sheet, so the fact rows alone would make accession
    ``-25-000004`` look like a report of fiscal 2023. A filing's own period is the latest
    period it reports; grouping by accession recovers it. Where the payload carries the
    filer's ``fy``/``fp`` labels they are kept, because they settle the January year-end
    ambiguity that dates cannot.
    """
    root = payload.get("facts") or {}
    grouped: dict[str, dict[str, Any]] = {}
    for namespace in ("us-gaap", "dei", "ifrs-full"):
        for element, body in (root.get(namespace) or {}).items():
            for unit, rows in (body.get("units") or {}).items():
                for row in rows or ():
                    accession = str(row.get("accn") or "")
                    if not accession:
                        continue
                    entry = grouped.setdefault(accession, {
                        "cik": str(payload.get("cik") or cik or ""),
                        "accession": accession, "forms": set(), "filed": set(),
                        "ends": set(), "annual_ends": set(), "fy": set(), "fp": set(),
                    })
                    entry["forms"].add(str(row.get("form") or ""))
                    if row.get("filed"):
                        entry["filed"].add(str(row["filed"])[:10])
                    if row.get("end"):
                        entry["ends"].add(str(row["end"])[:10])
                        start, end = _date(row.get("start")), _date(row.get("end"))
                        if start and end and 300 <= (end - start).days <= 400:
                            entry["annual_ends"].add(end.isoformat())
                    if row.get("fy") is not None:
                        entry["fy"].add(int(row["fy"]))
                    if row.get("fp"):
                        entry["fp"].add(str(row["fp"]))
    out: list[FilingRef] = []
    for accession, entry in sorted(grouped.items()):
        forms = sorted(form for form in entry["forms"] if form)
        form = _annual_form(forms) or (forms[0] if forms else "")
        # The filing's own period is the end of its longest annual duration, not the
        # latest date anywhere in it: a 10-K also carries subsequent-event dates and
        # comparatives, and taking the maximum would date the report months after it ends.
        ends = sorted(entry["annual_ends"]) or sorted(entry["ends"])
        if not ends or not entry["filed"]:
            continue
        fiscal_year = None
        fiscal_period = None
        if form in ANNUAL_FORMS or form == "10-K/A":
            candidates = sorted(entry["fy"])
            if len(candidates) == 1:
                fiscal_year = candidates[0]
            periods = sorted(entry["fp"])
            if len(periods) == 1:
                fiscal_period = periods[0]
        out.append(FilingRef(
            cik=entry["cik"], accession=accession, form=form,
            period_of_report=ends[-1], filed_date=sorted(entry["filed"])[-1],
            is_xbrl=True, fiscal_year=fiscal_year, fiscal_period=fiscal_period,
        ))
    return out


def _annual_form(forms: Sequence[str]) -> str | None:
    for form in forms:
        if form.upper().endswith("/A") and form.upper().split("/")[0] in ANNUAL_FORMS:
            return form
    for form in forms:
        if form.upper() in ANNUAL_FORMS:
            return form
    return None


def staleness(filing: FilingRef, *, now: str | datetime | None = None) -> dict[str, Any]:
    """How old a filing is relative to its own period and to the acquisition clock."""
    period_end = filing.period_end
    filed = _date(filing.filed_date)
    today = _date(now) if not isinstance(now, datetime) else now.date()
    out: dict[str, Any] = {"filing_lag_days": None, "age_days": None}
    if period_end and filed:
        out["filing_lag_days"] = (filed - period_end).days
    if filed and today:
        out["age_days"] = (today - filed).days
    return out


def conservative_cutoff(filing: FilingRef) -> str:
    """The earliest date a caller may safely claim this filing was public.

    Acceptance timestamps are US/Eastern wall-clock strings without an offset; treating
    one as UTC midnight would be up to five hours optimistic. The filing date is used
    instead, and the choice is visible to the caller.
    """
    return _iso(filing.filed_date) or ""


def window(period_end: date, days: int = WEEK_TOLERANCE_DAYS) -> tuple[date, date]:
    """The tolerance window around a nominal period end."""
    delta = timedelta(days=days)
    return period_end - delta, period_end + delta
