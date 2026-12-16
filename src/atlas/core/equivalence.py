"""How strongly one XBRL element is equivalent to one canonical concept.

The concept registry lists source tags per canonical concept in priority order. Priority is not
equivalence: ``us-gaap:Revenues`` and ``us-gaap:SalesRevenueGoodsNet`` are both "revenue" in some
loose sense, and treating them as the same number is exactly the failure this module prevents.

Every tag in the registry carries one of five declared classes:

``EXACT``
    The element's own definition is the canonical quantity. Substituting it is safe.
``CONDITIONAL``
    Equivalent only under a stated condition (gross vs net of assessed taxes, cover-date vs
    balance-sheet-date shares). The condition travels with the value.
``ISSUER_SPECIFIC``
    The filer's own extension element. Its definition lives in that filer's taxonomy, so it is
    comparable inside one issuer's history and never across issuers.
``DIFFERENT_DEFINITION``
    A related measure that is *not* the canonical quantity (goods-only revenue, profit including
    non-controlling interests, debt including current maturities). Available for a caller that
    asks for that definition by name; never substituted silently.
``UNRESOLVED``
    Nothing is declared about this element. Atlas reports it as unmapped rather than guessing.

The table is complete by test: every source tag in :mod:`atlas.core.concepts` must have a declared
class, so a new tag cannot be added to the registry without saying what it means.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

__all__ = [
    "Equivalence",
    "UNSUPPORTED_FAMILIES",
    "MappingAssessment",
    "TagMapping",
    "assess_tag",
    "declared_tags",
    "mappings_for",
]


#: Concept families Atlas deliberately does not map. Silence is not a classification: a caller that
#: asks for one of these gets a stated reason, so "unsupported" is visible in code and in reports.
UNSUPPORTED_FAMILIES: dict[str, str] = {
    "noncontrolling_interest": (
        "no canonical concept. us-gaap:MinorityInterest is a balance-sheet claim between "
        "liabilities and parent equity; folding it into either is a different quantity."),
    "total_debt": (
        "no single canonical XBRL aggregate. LongTermDebt, LongTermDebtNoncurrent and "
        "ShortTermBorrowings overlap differently by filer; total_debt is derived only by "
        "atlas.core.debt with explicit coverage, overlap and lease-liability policies."),
    "restricted_cash": (
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents combines restricted and "
        "unrestricted balances; it is declared different from cash_and_equivalents, and a "
        "restricted-only balance has no canonical concept."),
    "reit_ffo": (
        "funds from operations is a NAREIT-defined non-GAAP measure assembled by the filer; "
        "Atlas has no canonical FFO and will not derive one silently from net income plus D&A."),
    "bank_net_interest_income": (
        "bank statements use industry elements (InterestIncomeExpenseNet, "
        "InterestAndDividendIncomeOperating) that have no analogue in the industrial concept set."),
    "insurance_premiums_and_claims": (
        "premiums earned, losses and loss-adjustment expense and policy acquisition cost are "
        "insurance-specific and are not mapped to industrial revenue or expense concepts."),
    "segment_revenue": (
        "dimensional members (us-gaap:StatementBusinessSegmentsAxis) are preserved in the context; "
        "a segment total is never substituted for consolidated revenue."),
}


class Equivalence(str):
    EXACT = "exact_equivalence"
    CONDITIONAL = "conditional_equivalence"
    ISSUER_SPECIFIC = "issuer_specific_equivalence"
    DIFFERENT = "different_financial_definition"
    UNRESOLVED = "unresolved_or_unsupported"


ALL_CLASSES = (Equivalence.EXACT, Equivalence.CONDITIONAL, Equivalence.ISSUER_SPECIFIC,
               Equivalence.DIFFERENT, Equivalence.UNRESOLVED)

#: Registry prefixes and the namespaces they stand for. A namespace URI is preserved verbatim;
#: this map only lets a QName be compared with the registry's prefix form.
_NAMESPACE_PREFIX = {
    "http://fasb.org/us-gaap/": "us-gaap",
    "http://xbrl.us/": "us-gaap",
    "http://xbrl.sec.gov/dei/": "dei",
    "http://fasb.org/srt/": "srt",
    "http://xbrl.sec.gov/country/": "country",
}


@dataclass(frozen=True, slots=True)
class TagMapping:
    """One registry tag, with the class of equivalence it claims."""

    concept: str
    tag: str
    equivalence: str
    condition: str = ""

    @property
    def substitutable(self) -> bool:
        return self.equivalence == Equivalence.EXACT


@dataclass(frozen=True, slots=True)
class MappingAssessment:
    """What Atlas will and will not do with a tag it has just seen."""

    tag: str
    namespace: str
    local_name: str
    canonical: str | None
    equivalence: str
    condition: str
    reason: str

    @property
    def substitutable(self) -> bool:
        return self.equivalence == Equivalence.EXACT

    @property
    def comparable_across_issuers(self) -> bool:
        return self.equivalence in {Equivalence.EXACT, Equivalence.CONDITIONAL}


#: Every declared source tag and its class. Conditions are the reasons the tag is not exact.
_EQUIVALENCE: dict[str, dict[str, tuple[str, str]]] = {
    # ------------------------------------------------------------------ income
    "revenue": {
        "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax":
            (Equivalence.EXACT, ""),
        "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax":
            (Equivalence.CONDITIONAL,
             "gross of taxes assessed on the transaction; larger than the net figure"),
        "us-gaap:Revenues":
            (Equivalence.CONDITIONAL,
             "a total-revenue element that may include revenue outside the contract-with-customer "
             "line"),
        "us-gaap:SalesRevenueNet":
            (Equivalence.DIFFERENT,
             "pre-ASC 606 net sales; retained by filers for continuity, not the ASC 606 measure"),
        "us-gaap:SalesRevenueGoodsNet":
            (Equivalence.DIFFERENT, "goods only; excludes service revenue"),
    },
    "cost_of_revenue": {
        "us-gaap:CostOfRevenue": (Equivalence.EXACT, ""),
        "us-gaap:CostOfGoodsAndServicesSold":
            (Equivalence.CONDITIONAL,
             "the combined cost element; some filers exclude depreciation or occupancy from it"),
        "us-gaap:CostOfGoodsSold": (Equivalence.DIFFERENT, "goods only"),
        "us-gaap:CostOfServices": (Equivalence.DIFFERENT, "services only"),
    },
    "gross_profit": {"us-gaap:GrossProfit": (Equivalence.EXACT, "")},
    "operating_expenses": {"us-gaap:OperatingExpenses": (Equivalence.EXACT, "")},
    "research_and_development": {
        "us-gaap:ResearchAndDevelopmentExpense": (Equivalence.EXACT, "")},
    "selling_general_administrative": {
        "us-gaap:SellingGeneralAndAdministrativeExpense": (Equivalence.EXACT, "")},
    "operating_income": {"us-gaap:OperatingIncomeLoss": (Equivalence.EXACT, "")},
    "pretax_income": {
        "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest":
            (Equivalence.EXACT, ""),
        "us-gaap:IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments":
            (Equivalence.DIFFERENT,
             "removes the equity-method result from the pre-tax total"),
    },
    "income_tax_expense": {"us-gaap:IncomeTaxExpenseBenefit": (Equivalence.EXACT, "")},
    "net_income": {
        "us-gaap:NetIncomeLoss": (Equivalence.EXACT, ""),
        "us-gaap:ProfitLoss":
            (Equivalence.DIFFERENT,
             "includes the non-controlling-interest share; larger than net income attributable to "
             "the parent"),
    },
    "net_income_common": {
        "us-gaap:NetIncomeLossAvailableToCommonStockholdersBasic": (Equivalence.EXACT, "")},
    "eps_basic": {"us-gaap:EarningsPerShareBasic": (Equivalence.EXACT, "")},
    "eps_diluted": {"us-gaap:EarningsPerShareDiluted": (Equivalence.EXACT, "")},
    "weighted_average_shares_diluted": {
        "us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding": (Equivalence.EXACT, "")},
    "interest_expense": {
        "us-gaap:InterestExpenseNonoperating": (Equivalence.EXACT, ""),
        "us-gaap:InterestExpense":
            (Equivalence.DIFFERENT,
             "total interest expense, including the operating portion where a filer separates it"),
    },
    # ----------------------------------------------------------------- balance
    "assets": {"us-gaap:Assets": (Equivalence.EXACT, "")},
    "liabilities": {"us-gaap:Liabilities": (Equivalence.EXACT, "")},
    "equity": {
        "us-gaap:StockholdersEquity": (Equivalence.EXACT, ""),
        "us-gaap:StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest":
            (Equivalence.DIFFERENT, "includes non-controlling interests"),
    },
    "preferred_stock": {
        "us-gaap:PreferredStockValue": (Equivalence.EXACT, ""),
        "us-gaap:PreferredStockIncludingAdditionalPaidInCapitalNetOfDiscount":
            (Equivalence.DIFFERENT, "includes additional paid-in capital, net of discount"),
    },
    "cash_and_equivalents": {
        "us-gaap:CashAndCashEquivalentsAtCarryingValue": (Equivalence.EXACT, ""),
        "us-gaap:CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents":
            (Equivalence.DIFFERENT, "includes restricted cash"),
    },
    "short_term_investments": {
        "us-gaap:ShortTermInvestments": (Equivalence.EXACT, ""),
        "us-gaap:MarketableSecuritiesCurrent":
            (Equivalence.CONDITIONAL,
             "marketable securities may include items that are not investments (for example "
             "marketable loans at a bank)"),
        "us-gaap:AvailableForSaleSecuritiesDebtSecuritiesCurrent":
            (Equivalence.DIFFERENT, "available-for-sale debt securities only"),
    },
    "receivables": {
        "us-gaap:AccountsReceivableNetCurrent": (Equivalence.EXACT, ""),
        "us-gaap:ReceivablesNetCurrent":
            (Equivalence.CONDITIONAL, "includes non-trade receivables"),
    },
    "inventory": {"us-gaap:InventoryNet": (Equivalence.EXACT, "")},
    "long_term_debt": {
        "us-gaap:LongTermDebtNoncurrent": (Equivalence.EXACT, ""),
    },
    "long_term_debt_total": {
        "us-gaap:LongTermDebt":
            (Equivalence.DIFFERENT, "includes current maturities of long-term debt"),
    },
    "long_term_debt_current": {
        "us-gaap:LongTermDebtCurrent": (Equivalence.EXACT, ""),
    },
    "short_term_borrowings": {
        "us-gaap:ShortTermBorrowings":
            (Equivalence.CONDITIONAL, "includes commercial paper where the filer folds it in"),
    },
    "other_short_term_borrowings": {
        "us-gaap:OtherShortTermBorrowings":
            (Equivalence.CONDITIONAL, "other borrowings only; overlap with ShortTermBorrowings varies by filer"),
    },
    "commercial_paper": {
        "us-gaap:CommercialPaper": (Equivalence.DIFFERENT, "commercial paper only"),
    },
    "reported_total_debt": {
        "us-gaap:DebtLongtermAndShorttermCombinedAmount":
            (Equivalence.CONDITIONAL, "directly reported combined debt; accepted only when its "
                                       "declared scope matches gross borrowings excluding leases"),
    },
    "debt_including_capital_leases": {
        "us-gaap:DebtAndCapitalLeaseObligations":
            (Equivalence.DIFFERENT, "includes capital lease obligations"),
        "us-gaap:LongTermDebtAndCapitalLeaseObligations":
            (Equivalence.DIFFERENT, "includes capital lease obligations"),
        "us-gaap:DebtAndFinanceLeaseObligations":
            (Equivalence.DIFFERENT, "includes finance lease obligations"),
        "us-gaap:LongTermDebtAndFinanceLeaseObligations":
            (Equivalence.DIFFERENT, "includes finance lease obligations"),
    },
    "finance_lease_liability": {
        "us-gaap:FinanceLeaseLiability": (Equivalence.EXACT, ""),
    },
    "capital_lease_obligation": {
        "us-gaap:CapitalLeaseObligations":
            (Equivalence.CONDITIONAL, "legacy capital lease obligation; finance lease equivalent"),
    },
    "operating_lease_liability": {
        "us-gaap:OperatingLeaseLiability": (Equivalence.EXACT, ""),
    },
    "shares_outstanding": {
        "us-gaap:CommonStockSharesOutstanding": (Equivalence.EXACT, ""),
        "dei:EntityCommonStockSharesOutstanding":
            (Equivalence.CONDITIONAL,
             "cover-page count at the filing date, not at the balance-sheet instant"),
    },
    # ---------------------------------------------------------------- cashflow
    "operating_cash_flow": {
        "us-gaap:NetCashProvidedByUsedInOperatingActivities": (Equivalence.EXACT, ""),
        "us-gaap:NetCashProvidedByUsedInOperatingActivitiesContinuingOperations":
            (Equivalence.DIFFERENT, "excludes discontinued operations"),
    },
    "investing_cash_flow": {
        "us-gaap:NetCashProvidedByUsedInInvestingActivities": (Equivalence.EXACT, ""),
        "us-gaap:NetCashProvidedByUsedInInvestingActivitiesContinuingOperations":
            (Equivalence.DIFFERENT, "excludes discontinued operations"),
    },
    "financing_cash_flow": {
        "us-gaap:NetCashProvidedByUsedInFinancingActivities": (Equivalence.EXACT, ""),
        "us-gaap:NetCashProvidedByUsedInFinancingActivitiesContinuingOperations":
            (Equivalence.DIFFERENT, "excludes discontinued operations"),
    },
    "capex": {
        "us-gaap:PaymentsToAcquirePropertyPlantAndEquipment": (Equivalence.EXACT, ""),
        "us-gaap:PaymentsToAcquireProductiveAssets":
            (Equivalence.CONDITIONAL, "broader productive-asset base than property, plant and "
                                      "equipment"),
        "us-gaap:PaymentsForCapitalImprovements":
            (Equivalence.CONDITIONAL, "capital improvements; the usual REIT presentation"),
    },
    "depreciation_amortization": {
        "us-gaap:DepreciationDepletionAndAmortization": (Equivalence.EXACT, ""),
        "us-gaap:DepreciationAmortizationAndAccretionNet":
            (Equivalence.CONDITIONAL, "net of accretion"),
        "us-gaap:Depreciation": (Equivalence.DIFFERENT, "depreciation only; no amortisation"),
    },
    "dividends_paid": {
        "us-gaap:PaymentsOfDividends": (Equivalence.EXACT, ""),
        "us-gaap:PaymentsOfDividendsCommonStock": (Equivalence.DIFFERENT, "common only"),
    },
    "share_repurchases": {
        "us-gaap:PaymentsForRepurchaseOfCommonStock": (Equivalence.EXACT, "")},
}

_BY_TAG: dict[str, list[TagMapping]] = {}
for _concept, _tags in _EQUIVALENCE.items():
    for _tag, (_class, _condition) in _tags.items():
        _BY_TAG.setdefault(_tag, []).append(TagMapping(_concept, _tag, _class, _condition))


def _prefix_for(namespace: str) -> str:
    """Registry prefix for a namespace URI, or the URI itself for an unknown taxonomy."""
    for prefix, known in _NAMESPACE_PREFIX.items():
        if namespace.startswith(known):
            return prefix
    return namespace


def mappings_for(concept: str) -> tuple[TagMapping, ...]:
    """Every declared tag for one canonical concept, in priority order."""
    return tuple(TagMapping(concept, tag, equivalence, condition)
                 for tag, (equivalence, condition) in _EQUIVALENCE.get(concept, {}).items())


def declared_tags() -> Iterable[TagMapping]:
    for concept, tags in _EQUIVALENCE.items():
        for tag, (equivalence, condition) in tags.items():
            yield TagMapping(concept, tag, equivalence, condition)


def assess_tag(namespace: str, name: str) -> MappingAssessment:
    """Classify one observed element.

    ``namespace`` may be a registry prefix (``us-gaap``) or a full namespace URI. A URI from an
    unknown taxonomy is preserved verbatim and reported as issuer-specific: Atlas will not claim
    that a filer's extension element means the same as anyone else's element.
    """
    prefix = _prefix_for(namespace) if "://" in namespace else namespace
    tag = f"{prefix}:{name}"
    declared = _BY_TAG.get(tag)
    if declared:
        # A tag declared for more than one concept keeps every declaration; the first is the
        # primary reading and the rest are reported alongside it.
        primary = declared[0]
        return MappingAssessment(
            tag=tag,
            namespace=namespace,
            local_name=name,
            canonical=primary.concept,
            equivalence=primary.equivalence,
            condition=primary.condition,
            reason=("declared in the canonical registry"
                    + (f"; also listed under {', '.join(item.concept for item in declared[1:])}"
                       if len(declared) > 1 else "")),
        )
    if prefix not in {"us-gaap", "dei", "srt", "country"}:
        return MappingAssessment(
            tag=tag,
            namespace=namespace,
            local_name=name,
            canonical=None,
            equivalence=Equivalence.ISSUER_SPECIFIC,
            condition="",
            reason=("extension element: its definition is the filer's own and is not comparable "
                    "across issuers"),
        )
    return MappingAssessment(
        tag=tag,
        namespace=namespace,
        local_name=name,
        canonical=None,
        equivalence=Equivalence.UNRESOLVED,
        condition="",
        reason="no canonical concept declares this element; it stays unmapped",
    )
