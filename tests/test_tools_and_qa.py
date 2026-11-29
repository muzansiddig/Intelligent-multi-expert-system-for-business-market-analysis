"""Tests for free tools, deterministic financial modeling, and QA guardrails."""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

from pydantic import BaseModel

# Provide a lightweight stub for crewai.tools.BaseTool only when crewai is not yet installed
if "crewai" not in sys.modules:
    try:
        import crewai  # noqa: F401
    except ImportError:
        crewai_mod = types.ModuleType("crewai")
        crewai_tools_mod = types.ModuleType("crewai.tools")

        class _StubBaseTool(BaseModel):
            name: str = ""
            description: str = ""
            args_schema: type = BaseModel

            def run(self, **kwargs):
                return self._run(**kwargs)

        crewai_tools_mod.BaseTool = _StubBaseTool  # type: ignore[attr-defined]
        sys.modules["crewai"] = crewai_mod
        sys.modules["crewai.tools"] = crewai_tools_mod

from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
    QualityAssuranceConfig,
)
from enterprise_market_intelligence_system___multi_expert_ai.quality_assurance import (
    REPORT_FILES,
    build_task_guardrail,
    run_quality_audit,
    write_executive_summary_and_qa,
)
from enterprise_market_intelligence_system___multi_expert_ai.tools.financial_calculator_tool import (
    FinancialModelCalculatorTool,
    FinancialModelInput,
    compute_financial_model,
)
from enterprise_market_intelligence_system___multi_expert_ai.tools.web_scraper_tool import (
    SafeWebScraperTool,
    extract_clean_text,
)
from enterprise_market_intelligence_system___multi_expert_ai.tools.web_search_tool import (
    FreeWebSearchTool,
    _decode_ddg_href,
)


def test_financial_model_calculator_accuracy() -> None:
    params = FinancialModelInput(
        initial_investment=150_000,
        starting_customers=10,
        monthly_new_customers_base=8,
        monthly_arpu=1500,
        monthly_churn_rate=0.03,
        cac=3500,
        gross_margin=0.80,
        monthly_fixed_opex=20_000,
        annual_growth_acceleration=0.30,
        projection_years=5,
    )
    model = compute_financial_model(params)
    by_name = {sc["scenario"]: sc for sc in model["scenarios"]}

    assert set(by_name.keys()) == {"Conservative", "Base", "Optimistic"}
    for year_idx in range(5):
        assert (
            by_name["Conservative"]["annual_revenues_usd"][year_idx]
            < by_name["Base"]["annual_revenues_usd"][year_idx]
            < by_name["Optimistic"]["annual_revenues_usd"][year_idx]
        )

    # Exact unit economics check on Base scenario: LTV = (1500 * 0.80) / 0.03 = 40,000
    assert by_name["Base"]["ltv_usd"] == 40_000.0
    assert by_name["Base"]["cac_usd"] == 3_500.0
    assert by_name["Base"]["ltv_cac_ratio"] == round(40_000.0 / 3_500.0, 2)
    assert by_name["Base"]["cac_payback_months"] == round(3_500.0 / 1_200.0, 1)
    assert by_name["Base"]["break_even_month"] is not None

    tool = FinancialModelCalculatorTool()
    markdown_out = tool._run(
        initial_investment=150_000,
        monthly_new_customers_base=8,
        monthly_arpu=1500,
        cac=3500,
    )
    assert "Conservative" in markdown_out
    assert "Optimistic" in markdown_out
    assert "LTV:CAC" in markdown_out


def test_free_web_search_tool_html_parsing_and_ddg_decode() -> None:
    decoded = _decode_ddg_href(
        "//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fmarket-report&rut=abc"
    )
    assert decoded == "https://example.com/market-report"

    sample_html = """
    <html><body>
      <div class="result">
        <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Freport">
          Global Digital Marketing Report 2025
        </a>
        <a class="result__snippet">Market size reached $74.8B with 12.8% CAGR.</a>
      </div>
    </body></html>
    """
    mock_resp = MagicMock()
    mock_resp.text = sample_html
    mock_resp.raise_for_status.return_value = None

    tool = FreeWebSearchTool()
    with (
        patch(
            "enterprise_market_intelligence_system___multi_expert_ai.tools.web_search_tool._search_via_ddgs_package",
            return_value=[],
        ),
        patch("requests.post", return_value=mock_resp),
    ):
        output = tool._run("digital marketing market size")
        assert "Global Digital Marketing Report 2025" in output
        assert "https://example.com/report" in output
        assert "$74.8B" in output


def test_safe_web_scraper_strips_noise_and_handles_invalid_url() -> None:
    html = """
    <html>
      <head><title>Competitor Pricing</title><style>.x{color:red}</style></head>
      <body>
        <nav>Menu Home</nav>
        <script>console.log('ignore')</script>
        <h1>Enterprise Plan</h1>
        <p>$1,500 per month with API access.</p>
        <footer>Copyright 2025</footer>
      </body>
    </html>
    """
    cleaned = extract_clean_text(html, max_chars=500)
    assert "Competitor Pricing" in cleaned
    assert "Enterprise Plan" in cleaned
    assert "console.log" not in cleaned
    assert "Menu Home" not in cleaned

    scraper = SafeWebScraperTool()
    assert "Invalid URL" in scraper._run("not-a-valid-url")


def _sample_rich_outputs() -> dict[str, str]:
    filler = "Detailed strategic insight backed by quantitative analysis. " * 18
    return {
        "strategic_market_intelligence": (
            f"# Market Analysis\nTAM is $74.8 billion with 12.8% CAGR across top 3 segment priorities. "
            f"Competitor SWOT analysis covers top 10 players, entry barriers, risk mitigation, and recommendations. "
            f"Sources: https://example.com/industry-report\n{filler}"
        ),
        "growth_marketing_strategy": (
            f"# Marketing Plan\nMulti-channel customer acquisition across 5 channels with projected CAC and ROI. "
            f"Account-based marketing (ABM) targets top 50 accounts alongside a 20-piece content calendar, "
            f"messaging value proposition, conversion KPIs, and a 90-day launch timeline.\n{filler}"
        ),
        "financial_modeling_revenue_optimization": (
            f"# Financial Model\nConservative, Base, and Optimistic 5-year projections show $1.2M revenue, "
            f"LTV of $40,000, CAC of $3,500, payback period of 2.9 months, break-even in Month 9, and 340% ROI.\n{filler}"
        ),
        "advanced_sales_intelligence_execution": (
            f"# Sales Operations\n25 qualified target prospect companies with decision-maker buyer mapping "
            f"(CEO, CMO, VP Sales), multi-touch outreach sequences, objection playbook, and pipeline conversion KPIs.\n{filler}"
        ),
        "technical_solutions_integration_architecture": (
            f"# Technical Implementation Guide\nTarget tech stack analysis, REST API integration architecture, "
            f"workflow automation ROI, security & scalability feasibility assessment, and Phase 1 / Month 1-6 timeline.\n{filler}"
        ),
        "operational_excellence_feedback_integration": (
            f"# Operations Excellence Plan\nCross-agent validation aligns market strategy positioning, "
            f"marketing acquisition campaigns, financial revenue ROI budget, sales pipeline targets, and "
            f"technical automation integration across a Q1-Q4 roadmap with KPI dashboard metrics and feedback loops.\n{filler}"
        ),
    }


def test_guardrails_accept_complete_and_reject_incomplete_outputs() -> None:
    qa_cfg = QualityAssuranceConfig(min_word_count=50)
    rich = _sample_rich_outputs()

    for task_name, text in rich.items():
        guardrail = build_task_guardrail(task_name, qa_cfg)
        ok, payload = guardrail(text)
        assert ok is True, f"Guardrail unexpectedly failed for {task_name}: {payload}"

    # Brief / incomplete financial output should fail
    fin_guard = build_task_guardrail("financial_modeling_revenue_optimization", qa_cfg)
    ok, feedback = fin_guard("Revenue will probably grow nicely.")
    assert ok is False
    assert "brief" in feedback.lower() or "financial" in feedback.lower()


def test_quality_audit_and_executive_summary_generation(tmp_path: Path) -> None:
    qa_cfg = QualityAssuranceConfig(min_word_count=50)
    rich = _sample_rich_outputs()

    audit = run_quality_audit(rich, qa_cfg)
    assert audit["overall_passed"] is True
    assert audit["passed_tasks"] == 6
    assert all(audit["pillars"].values())

    summary_path, qa_path, written_audit = write_executive_summary_and_qa(
        output_dir=tmp_path,
        inputs={
            "target_market": "Digital Marketing Agencies",
            "region": "North America",
            "timeframe": "2025-2026",
            "focus": "B2B Enterprise",
        },
        model_used="ollama/llama3.2",
        elapsed_seconds=42.5,
        outputs_by_task=rich,
        qa_config=qa_cfg,
    )

    assert summary_path.exists()
    assert qa_path.exists()
    assert written_audit["overall_passed"] is True

    # All 6 individual Markdown reports should exist
    for filename, _title in REPORT_FILES.values():
        assert (tmp_path / filename).exists()

    summary_text = summary_path.read_text(encoding="utf-8")
    assert "Digital Marketing Agencies" in summary_text
    assert "Built-in Quality Assurance Verification" in summary_text
    assert "6/6 reports passed" in summary_text

    parsed_qa = json.loads(qa_path.read_text(encoding="utf-8"))
    assert parsed_qa["overall_passed"] is True


def test_execute_analysis_end_to_end_with_mocked_crew(tmp_path: Path) -> None:
    from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
        AppConfig,
        ExecutionConfig,
        LLMConfig,
        QualityAssuranceConfig,
    )
    from enterprise_market_intelligence_system___multi_expert_ai.main import (
        execute_analysis,
    )

    rich = _sample_rich_outputs()
    fake_tasks_output = [
        types.SimpleNamespace(name=task_name, raw=text)
        for task_name, text in rich.items()
    ]
    fake_result = types.SimpleNamespace(
        raw=rich["operational_excellence_feedback_integration"],
        tasks_output=fake_tasks_output,
    )

    fake_crew_obj = MagicMock()
    fake_crew_obj.kickoff.return_value = fake_result

    fake_crew_cls = MagicMock()
    fake_crew_cls.return_value.crew.return_value = fake_crew_obj

    fake_crew_module = types.ModuleType(
        "enterprise_market_intelligence_system___multi_expert_ai.crew"
    )
    fake_crew_module.EnterpriseMarketIntelligenceSystemMultiExpertAiCrew = fake_crew_cls  # type: ignore[attr-defined]

    app_cfg = AppConfig(
        llm=LLMConfig(model="ollama/llama3.2"),
        execution=ExecutionConfig(output_dir=str(tmp_path), verbose=False),
        quality_assurance=QualityAssuranceConfig(min_word_count=50),
    )

    with (
        patch.dict(
            sys.modules,
            {
                "enterprise_market_intelligence_system___multi_expert_ai.crew": fake_crew_module
            },
        ),
        patch(
            "enterprise_market_intelligence_system___multi_expert_ai.main.check_environment",
            return_value={"llm_ready": True, "llm_note": "OK"},
        ),
    ):
        outcome = execute_analysis(
            app_cfg,
            {
                "target_market": "SaaS Companies",
                "region": "Global",
                "timeframe": "2024-2025",
                "focus": "B2B Enterprise",
            },
        )

    out_dir = Path(outcome["output_dir"])
    assert out_dir.exists()
    assert (out_dir / "00_executive_summary.md").exists()
    assert (out_dir / "qa_validation_report.json").exists()
    for filename, _ in REPORT_FILES.values():
        assert (out_dir / filename).exists()
    assert outcome["audit"]["overall_passed"] is True


def test_execute_analysis_handles_streaming_output_without_premature_result_access(
    tmp_path: Path,
) -> None:
    from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
        AppConfig,
        ExecutionConfig,
        LLMConfig,
        QualityAssuranceConfig,
    )
    from enterprise_market_intelligence_system___multi_expert_ai.main import (
        execute_analysis,
    )

    rich = _sample_rich_outputs()
    fake_tasks_output = [
        types.SimpleNamespace(name=task_name, raw=text)
        for task_name, text in rich.items()
    ]
    final_crew_output = types.SimpleNamespace(
        raw=rich["operational_excellence_feedback_integration"],
        tasks_output=fake_tasks_output,
    )

    class _StrictStreamingOutput:
        def __init__(self) -> None:
            self._completed = False

        def __iter__(self):
            yield types.SimpleNamespace(
                task_name="strategic_market_intelligence", content="Hello "
            )
            yield types.SimpleNamespace(
                task_name="strategic_market_intelligence", content="world!"
            )
            self._completed = True

        @property
        def result(self):
            if not self._completed:
                raise RuntimeError(
                    "Streaming has not completed yet. Iterate over all chunks before accessing result."
                )
            return final_crew_output

    fake_crew_obj = MagicMock()
    fake_crew_obj.kickoff.return_value = _StrictStreamingOutput()

    fake_crew_cls = MagicMock()
    fake_crew_cls.return_value.crew.return_value = fake_crew_obj

    fake_crew_module = types.ModuleType(
        "enterprise_market_intelligence_system___multi_expert_ai.crew"
    )
    fake_crew_module.EnterpriseMarketIntelligenceSystemMultiExpertAiCrew = fake_crew_cls  # type: ignore[attr-defined]

    app_cfg = AppConfig(
        llm=LLMConfig(model="ollama/llama3.2"),
        execution=ExecutionConfig(output_dir=str(tmp_path), verbose=False, stream=True),
        quality_assurance=QualityAssuranceConfig(min_word_count=50),
    )

    with (
        patch.dict(
            sys.modules,
            {
                "enterprise_market_intelligence_system___multi_expert_ai.crew": fake_crew_module
            },
        ),
        patch(
            "enterprise_market_intelligence_system___multi_expert_ai.main.check_environment",
            return_value={"llm_ready": True, "llm_note": "OK"},
        ),
    ):
        outcome = execute_analysis(
            app_cfg,
            {
                "target_market": "Digital Marketing Agencies",
                "region": "North America",
                "timeframe": "2025-2026",
                "focus": "B2B Enterprise",
            },
        )

    assert outcome["audit"]["overall_passed"] is True

