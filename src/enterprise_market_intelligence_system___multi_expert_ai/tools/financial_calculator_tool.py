"""Deterministic multi-scenario financial modeling & ROI calculator tool."""

from __future__ import annotations

import json
import math
from typing import Any, Dict, List, Optional, Type

from pydantic import BaseModel, ConfigDict, Field

try:
    from crewai.tools import BaseTool
except ImportError:  # Lightweight serverless runtime without heavy CrewAI extras
    class BaseTool(BaseModel):  # type: ignore[no-redef]
        name: str = ""
        description: str = ""
        args_schema: Type[BaseModel] = BaseModel


class FinancialModelInput(BaseModel):
    """Input parameters for multi-scenario SaaS / B2B financial modeling."""

    model_config = ConfigDict(allow_inf_nan=False)

    initial_investment: float = Field(
        ...,
        gt=0,
        le=1e12,
        description="Upfront capital / launch investment in USD (e.g., 150000).",
    )
    starting_customers: int = Field(
        default=10,
        ge=1,
        le=10_000_000,
        description="Number of active paying customers at launch (Month 1).",
    )
    monthly_new_customers_base: float = Field(
        ...,
        gt=0,
        le=10_000_000,
        description="Expected average new customers acquired per month in Base scenario.",
    )
    monthly_arpu: float = Field(
        ...,
        gt=0,
        le=1e9,
        description="Average Revenue Per User / Account per month in USD (e.g., 1500).",
    )
    monthly_churn_rate: float = Field(
        default=0.03,
        ge=0.001,
        le=0.5,
        description="Monthly customer churn rate as decimal (e.g., 0.03 for 3%).",
    )
    cac: float = Field(
        ...,
        gt=0,
        le=1e9,
        description="Customer Acquisition Cost per customer in USD (e.g., 4500).",
    )
    gross_margin: float = Field(
        default=0.75,
        gt=0.05,
        le=0.99,
        description="Gross margin as decimal (e.g., 0.75 for 75%).",
    )
    monthly_fixed_opex: float = Field(
        default=25000.0,
        ge=0,
        le=1e11,
        description="Monthly fixed operating expenses excluding CAC in USD.",
    )
    annual_growth_acceleration: float = Field(
        default=0.35,
        ge=0.0,
        le=2.0,
        description="Annual YoY increase in monthly acquisition pace (e.g., 0.35 = +35%/yr).",
    )
    projection_years: int = Field(
        default=5,
        ge=3,
        le=5,
        description="Number of years to project (3 or 5).",
    )


def _simulate_scenario(
    *,
    name: str,
    acquisition_multiplier: float,
    churn_multiplier: float,
    initial_investment: float,
    starting_customers: int,
    monthly_new_customers_base: float,
    monthly_arpu: float,
    monthly_churn_rate: float,
    cac: float,
    gross_margin: float,
    monthly_fixed_opex: float,
    annual_growth_acceleration: float,
    projection_years: int,
) -> Dict[str, Any]:
    """Run deterministic month-by-month financial projection for a scenario."""
    customers = float(starting_customers)
    churn = min(max(monthly_churn_rate * churn_multiplier, 0.0001), 0.80)
    cumulative_net_cash = -initial_investment
    break_even_month: Optional[int] = None

    annual_revenues: List[float] = []
    annual_net_profits: List[float] = []
    annual_ending_customers: List[int] = []

    total_months = projection_years * 12
    year_rev = 0.0
    year_profit = 0.0

    for month in range(1, total_months + 1):
        year_idx = (month - 1) // 12
        monthly_acquired = (
            monthly_new_customers_base
            * acquisition_multiplier
            * ((1.0 + annual_growth_acceleration) ** year_idx)
        )
        customers = max(0.0, customers * (1.0 - churn) + monthly_acquired)

        revenue = customers * monthly_arpu
        gross_profit = revenue * gross_margin
        acquisition_spend = monthly_acquired * cac
        # Scale fixed opex modestly each year to reflect team/ops growth
        scaled_opex = monthly_fixed_opex * ((1.0 + 0.20) ** year_idx)
        net_profit = gross_profit - acquisition_spend - scaled_opex

        cumulative_net_cash += net_profit
        if break_even_month is None and cumulative_net_cash >= 0:
            break_even_month = month

        year_rev += revenue
        year_profit += net_profit

        if month % 12 == 0:
            annual_revenues.append(round(year_rev, 2))
            annual_net_profits.append(round(year_profit, 2))
            annual_ending_customers.append(int(round(customers)))
            year_rev = 0.0
            year_profit = 0.0

    ltv = (monthly_arpu * gross_margin) / churn
    ltv_cac_ratio = ltv / cac
    monthly_gross_per_customer = monthly_arpu * gross_margin
    payback_months = cac / monthly_gross_per_customer

    three_year_profit = sum(annual_net_profits[:3])
    roi_3yr_pct = (three_year_profit / initial_investment) * 100.0
    total_profit = sum(annual_net_profits)
    roi_total_pct = (total_profit / initial_investment) * 100.0

    cagr_pct = 0.0
    if len(annual_revenues) >= 2 and annual_revenues[0] > 0:
        years_span = len(annual_revenues) - 1
        cagr_pct = (
            (annual_revenues[-1] / annual_revenues[0]) ** (1.0 / years_span) - 1.0
        ) * 100.0

    return {
        "scenario": name,
        "monthly_churn_pct": round(churn * 100.0, 2),
        "annual_revenues_usd": annual_revenues,
        "annual_net_profits_usd": annual_net_profits,
        "annual_ending_customers": annual_ending_customers,
        "ltv_usd": round(ltv, 2),
        "cac_usd": round(cac, 2),
        "ltv_cac_ratio": round(ltv_cac_ratio, 2),
        "cac_payback_months": round(payback_months, 1),
        "break_even_month": break_even_month,
        "roi_3yr_pct": round(roi_3yr_pct, 1),
        "roi_total_pct": round(roi_total_pct, 1),
        "revenue_cagr_pct": round(cagr_pct, 1),
    }


def compute_financial_model(params: FinancialModelInput) -> Dict[str, Any]:
    """Compute Conservative, Base, and Optimistic financial model scenarios."""
    scenarios = [
        _simulate_scenario(
            name="Conservative",
            acquisition_multiplier=0.70,
            churn_multiplier=1.25,
            initial_investment=params.initial_investment,
            starting_customers=params.starting_customers,
            monthly_new_customers_base=params.monthly_new_customers_base,
            monthly_arpu=params.monthly_arpu,
            monthly_churn_rate=params.monthly_churn_rate,
            cac=params.cac,
            gross_margin=params.gross_margin,
            monthly_fixed_opex=params.monthly_fixed_opex,
            annual_growth_acceleration=params.annual_growth_acceleration,
            projection_years=params.projection_years,
        ),
        _simulate_scenario(
            name="Base",
            acquisition_multiplier=1.00,
            churn_multiplier=1.00,
            initial_investment=params.initial_investment,
            starting_customers=params.starting_customers,
            monthly_new_customers_base=params.monthly_new_customers_base,
            monthly_arpu=params.monthly_arpu,
            monthly_churn_rate=params.monthly_churn_rate,
            cac=params.cac,
            gross_margin=params.gross_margin,
            monthly_fixed_opex=params.monthly_fixed_opex,
            annual_growth_acceleration=params.annual_growth_acceleration,
            projection_years=params.projection_years,
        ),
        _simulate_scenario(
            name="Optimistic",
            acquisition_multiplier=1.35,
            churn_multiplier=0.80,
            initial_investment=params.initial_investment,
            starting_customers=params.starting_customers,
            monthly_new_customers_base=params.monthly_new_customers_base,
            monthly_arpu=params.monthly_arpu,
            monthly_churn_rate=params.monthly_churn_rate,
            cac=params.cac,
            gross_margin=params.gross_margin,
            monthly_fixed_opex=params.monthly_fixed_opex,
            annual_growth_acceleration=params.annual_growth_acceleration,
            projection_years=params.projection_years,
        ),
    ]

    return {
        "assumptions": params.model_dump(),
        "scenarios": scenarios,
    }


def _fmt_usd(amount: float) -> str:
    if abs(amount) >= 1_000_000:
        return f"${amount / 1_000_000:,.2f}M"
    if abs(amount) >= 1_000:
        return f"${amount / 1_000:,.1f}K"
    return f"${amount:,.2f}"


def format_financial_model_markdown(model: Dict[str, Any]) -> str:
    """Render computed multi-scenario financial model as verified Markdown + JSON."""
    scenarios = model["scenarios"]
    years = len(scenarios[0]["annual_revenues_usd"])

    header_cols = " | ".join([f"Year {i}" for i in range(1, years + 1)])
    sep_cols = " | ".join(["---:" for _ in range(years)])

    lines = [
        "### Verified Multi-Scenario Revenue Projections",
        "",
        f"| Scenario | {header_cols} | CAGR | 3-Yr ROI | Break-Even |",
        f"| --- | {sep_cols} | ---: | ---: | :---: |",
    ]
    for sc in scenarios:
        revs = " | ".join(_fmt_usd(v) for v in sc["annual_revenues_usd"])
        be = f"Month {sc['break_even_month']}" if sc["break_even_month"] else f">{years * 12} mo"
        lines.append(
            f"| {sc['scenario']} | {revs} | {sc['revenue_cagr_pct']}% | "
            f"{sc['roi_3yr_pct']}% | {be} |"
        )

    lines.extend(
        [
            "",
            "### Verified Unit Economics",
            "",
            "| Scenario | LTV | CAC | LTV:CAC | Payback Period | Monthly Churn |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for sc in scenarios:
        lines.append(
            f"| {sc['scenario']} | {_fmt_usd(sc['ltv_usd'])} | {_fmt_usd(sc['cac_usd'])} | "
            f"{sc['ltv_cac_ratio']}x | {sc['cac_payback_months']} months | "
            f"{sc['monthly_churn_pct']}% |"
        )

    lines.extend(
        [
            "",
            "### Raw Verified JSON",
            "```json",
            json.dumps(model, indent=2),
            "```",
        ]
    )
    return "\n".join(lines)


class FinancialModelCalculatorTool(BaseTool):
    """Calculates verified multi-scenario revenue, LTV:CAC, payback, break-even, and ROI."""

    name: str = "financial_model_calculator"
    description: str = (
        "Computes mathematically verified multi-scenario (Conservative, Base, Optimistic) "
        "3-to-5-year revenue projections, LTV, CAC, LTV:CAC ratio, CAC payback period, "
        "break-even month, CAGR, and ROI percentages. Always call this tool to generate "
        "accurate financial numbers rather than doing mental arithmetic."
    )
    args_schema: Type[BaseModel] = FinancialModelInput

    def _run(
        self,
        initial_investment: float,
        monthly_new_customers_base: float,
        monthly_arpu: float,
        cac: float,
        starting_customers: int = 10,
        monthly_churn_rate: float = 0.03,
        gross_margin: float = 0.75,
        monthly_fixed_opex: float = 25000.0,
        annual_growth_acceleration: float = 0.35,
        projection_years: int = 5,
    ) -> str:
        params = FinancialModelInput(
            initial_investment=initial_investment,
            starting_customers=starting_customers,
            monthly_new_customers_base=monthly_new_customers_base,
            monthly_arpu=monthly_arpu,
            monthly_churn_rate=monthly_churn_rate,
            cac=cac,
            gross_margin=gross_margin,
            monthly_fixed_opex=monthly_fixed_opex,
            annual_growth_acceleration=annual_growth_acceleration,
            projection_years=projection_years,
        )
        result = compute_financial_model(params)
        # Ensure no NaN/Inf values ever leak
        for sc in result["scenarios"]:
            if not math.isfinite(sc["ltv_usd"]) or not math.isfinite(sc["roi_3yr_pct"]):
                return "Error: Invalid financial assumptions produced non-finite metrics."
        return format_financial_model_markdown(result)
