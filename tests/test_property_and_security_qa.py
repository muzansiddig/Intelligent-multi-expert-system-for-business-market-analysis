"""Property-Based Mathematical QA, Regression Tests (D-09..D-13), and OWASP Security Tests."""

from __future__ import annotations

import math
import random
from pathlib import Path

import pytest
from pydantic import ValidationError

from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
    find_project_root,
)
from enterprise_market_intelligence_system___multi_expert_ai.memory_store import (
    LocalMemoryStore,
)
from enterprise_market_intelligence_system___multi_expert_ai.tools.financial_calculator_tool import (
    FinancialModelInput,
    compute_financial_model,
)
from enterprise_market_intelligence_system___multi_expert_ai.web_app import (
    is_allowed_origin,
)


def test_property_based_financial_invariants_across_200_random_models() -> None:
    """Property-based verification across 200 randomized valid financial models."""
    rng = random.Random(42)

    for _ in range(200):
        params = FinancialModelInput(
            initial_investment=rng.uniform(1_000, 50_000_000),
            starting_customers=rng.randint(1, 50_000),
            monthly_new_customers_base=rng.uniform(0.5, 5_000),
            monthly_arpu=rng.uniform(5.0, 250_000.0),
            monthly_churn_rate=rng.uniform(0.001, 0.5),
            cac=rng.uniform(10.0, 500_000.0),
            gross_margin=rng.uniform(0.10, 0.99),
            monthly_fixed_opex=rng.uniform(0.0, 2_000_000.0),
            annual_growth_acceleration=rng.uniform(0.0, 2.0),
            projection_years=rng.choice([3, 4, 5]),
        )
        out = compute_financial_model(params)
        by_name = {s["scenario"]: s for s in out["scenarios"]}
        cons, base, opt = by_name["Conservative"], by_name["Base"], by_name["Optimistic"]

        # Invariant 1: Every metric must be finite (no NaN / Inf)
        for sc in (cons, base, opt):
            for key in ("ltv_usd", "cac_usd", "ltv_cac_ratio", "cac_payback_months", "roi_3yr_pct", "revenue_cagr_pct"):
                assert math.isfinite(sc[key]), f"Non-finite {key} in {sc['scenario']}"
            assert len(sc["annual_revenues_usd"]) == params.projection_years

        # Invariant 2: Strict revenue monotonicity across scenarios every year
        for y in range(params.projection_years):
            assert cons["annual_revenues_usd"][y] < base["annual_revenues_usd"][y] < opt["annual_revenues_usd"][y]

        # Invariant 3: Churn monotonicity (Conservative >= Base >= Optimistic)
        assert cons["monthly_churn_pct"] >= base["monthly_churn_pct"] >= opt["monthly_churn_pct"]

        # Invariant 4: Exact Base LTV & Payback mathematical identity
        expected_ltv = round((params.monthly_arpu * params.gross_margin) / params.monthly_churn_rate, 2)
        expected_payback = round(params.cac / (params.monthly_arpu * params.gross_margin), 1)
        assert math.isclose(base["ltv_usd"], expected_ltv, rel_tol=1e-5, abs_tol=0.02)
        assert math.isclose(base["cac_payback_months"], expected_payback, rel_tol=1e-5, abs_tol=0.11)

        # Invariant 5: Deterministic repeatability (calling twice yields bit-identical output)
        assert compute_financial_model(params) == out


def test_regression_d09_low_enterprise_churn_not_clamped() -> None:
    """Regression D-09: monthly_churn_rate=0.001 must NOT be clamped up to 0.005."""
    out = compute_financial_model(
        FinancialModelInput(
            initial_investment=100_000,
            monthly_new_customers_base=5,
            monthly_arpu=1000,
            monthly_churn_rate=0.001,
            cac=2000,
            gross_margin=0.80,
        )
    )
    by_name = {s["scenario"]: s for s in out["scenarios"]}
    assert by_name["Base"]["monthly_churn_pct"] == 0.1
    assert by_name["Optimistic"]["monthly_churn_pct"] == 0.08
    assert by_name["Conservative"]["monthly_churn_pct"] == 0.12
    assert by_name["Base"]["ltv_usd"] == 800_000.0


def test_regression_d10_rejects_inf_nan_and_extreme_overflow() -> None:
    """Regression D-10: inf, -inf, nan, and >1e12 overflow inputs must be rejected."""
    for bad_val in (float("inf"), float("-inf"), float("nan"), 1e15):
        with pytest.raises(ValidationError):
            FinancialModelInput(
                initial_investment=bad_val,
                monthly_new_customers_base=5,
                monthly_arpu=1000,
                cac=2000,
            )


def test_regression_d11_no_inline_onclick_xss_in_web_ui() -> None:
    """Regression D-11: Ensure zero single-quoted inline onclick JSON interpolations."""
    root = find_project_root()
    html = (
        root
        / "src"
        / "enterprise_market_intelligence_system___multi_expert_ai"
        / "web"
        / "index.html"
    ).read_text(encoding="utf-8")
    assert "onclick='open" not in html
    assert "onclick='useStarter" not in html
    assert "onclick='deleteConversation" not in html
    assert "&#39;" in html
    assert "data-action=" in html


def test_regression_d12_csrf_origin_validation() -> None:
    """Regression D-12: Allow localhost & deployed same-origin hosts, block cross-site CSRF."""
    assert is_allowed_origin(None) is True
    assert is_allowed_origin("http://127.0.0.1:8000") is True
    assert is_allowed_origin("http://localhost:8000") is True
    assert (
        is_allowed_origin(
            "https://my-ai-app.vercel.app", request_host="my-ai-app.vercel.app"
        )
        is True
    )
    assert (
        is_allowed_origin(
            "https://evil-attacker.com", request_host="my-ai-app.vercel.app"
        )
        is False
    )
    assert is_allowed_origin("http://evil-attacker.com") is False
    assert is_allowed_origin("https://127.0.0.1.evil.com") is False
    assert is_allowed_origin("javascript:alert(1)") is False


def test_vercel_root_main_exports_asgi_app() -> None:
    """Vercel Python runtime requires top-level `app` variable in root main.py."""
    import importlib.util

    root = find_project_root()
    spec = importlib.util.spec_from_file_location("vercel_root_main", root / "main.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "app")
    assert callable(mod.app)


def test_serverless_six_expert_engine_generates_all_reports_without_crewai(
    tmp_path: Path,
) -> None:
    """Verify lightweight Vercel 6-expert engine works end-to-end with zero CrewAI dependency."""
    from unittest.mock import patch

    from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
        AppConfig,
        ExecutionConfig,
        LLMConfig,
        QualityAssuranceConfig,
        ToolsConfig,
    )
    from enterprise_market_intelligence_system___multi_expert_ai.quality_assurance import (
        REPORT_FILES,
    )
    from enterprise_market_intelligence_system___multi_expert_ai.serverless_engine import (
        run_lightweight_six_expert_analysis,
    )

    pad = "Detailed consulting-grade strategic analysis grounded in verified market metrics. " * 12
    canned = [
        f"# Market\nTAM is $15B with 12% CAGR, 3 segments, SWOT competitors, entry risks, Sources: https://example.com\n{pad}",
        f"# Marketing\n5 channels with CAC, ROI, ABM top 50, content calendar, messaging KPIs, 90-day timeline.\n{pad}",
        f"# Finance\nConservative, Base, Optimistic 5-year projections $2.1M, LTV $40K, CAC $3K, ROI 340%, break-even Month 8.\n{pad}",
        f"# Sales\n25 prospect companies, decision-maker CEO/CTO mapping, outreach playbook, objection pipeline conversion.\n{pad}",
        f"# Tech\nTech stack, REST API integration, automation ROI, security scalability feasibility, Phase 1 Month 1-3 timeline.\n{pad}",
        f"# Ops\nAligns strategy market, marketing acquisition, financial ROI budget, sales pipeline, technical integration, Q1-Q4 KPIs feedback.\n{pad}",
    ]
    call_idx = {"i": 0}

    def fake_llm(_cfg, _msgs, *, stream=False, on_delta=None):
        text = canned[min(call_idx["i"], len(canned) - 1)]
        call_idx["i"] += 1
        if on_delta:
            on_delta(text[:40])
        return text

    streamed = []
    cfg = AppConfig(
        llm=LLMConfig(provider="openai", model="openai/gpt-4o-mini", api_key="sk-test"),
        execution=ExecutionConfig(stream=True),
        tools=ToolsConfig(web_search_enabled=False),
        quality_assurance=QualityAssuranceConfig(min_word_count=30),
    )

    with patch(
        "enterprise_market_intelligence_system___multi_expert_ai.serverless_engine.call_lightweight_chat_llm",
        side_effect=fake_llm,
    ):
        outcome = run_lightweight_six_expert_analysis(
            cfg,
            {
                "target_market": "SaaS Companies",
                "region": "Global",
                "timeframe": "2025-2026",
                "focus": "B2B Enterprise",
            },
            tmp_path,
            on_chunk=lambda t, c: streamed.append((t, c)),
        )

    assert outcome["audit"]["overall_passed"] is True
    assert outcome["audit"]["average_quality_score"] == 100.0
    assert (tmp_path / "00_executive_summary.md").exists()
    assert (tmp_path / "qa_validation_report.json").exists()
    for filename, _ in REPORT_FILES.values():
        assert (tmp_path / filename).exists()
    assert len(streamed) >= 6


def test_local_runs_free_ollama_while_server_requires_openai_with_session_isolation(
    tmp_path: Path,
) -> None:
    from unittest.mock import patch

    from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
        AppConfig,
        check_environment,
        save_env_key,
    )

    # 1. Local mode: free Ollama, serverless=False
    with (
        patch.dict("os.environ", {}, clear=True),
        patch(
            "enterprise_market_intelligence_system___multi_expert_ai.config_loader.list_ollama_models",
            return_value=["llama3.2:latest"],
        ),
    ):
        local_env = check_environment(AppConfig())
        assert local_env["serverless"] is False
        assert local_env["resolved_model"] == "ollama/llama3.2:latest"
        assert local_env["llm_ready"] is True

    # 2. Cloud server (Vercel): serverless=True, requires OpenAI key, never leaks into os.environ
    with patch.dict("os.environ", {"VERCEL": "1"}, clear=True):
        cloud_env = check_environment(AppConfig())
        assert cloud_env["serverless"] is True
        assert cloud_env["resolved_model"] == "openai/gpt-4o-mini"
        assert cloud_env["llm_ready"] is False

        # Saving key on serverless must NOT write .env or pollute shared os.environ
        save_env_key(tmp_path, "OPENAI_API_KEY", "sk-visitor-private")
        assert not (tmp_path / ".env").exists()
        import os

        assert "OPENAI_API_KEY" not in os.environ


def test_regression_d13_sqlite_like_wildcards_escaped(tmp_path: Path) -> None:
    """Regression D-13: Searching for literal '%' or '_' must NOT match unrelated records."""
    store = LocalMemoryStore(tmp_path / "like_test.db")
    store.create_conversation("Growth 50% Target", summary="Strong margin")
    store.create_conversation("Growth 500 Target", summary="Numeric without percent")
    store.create_conversation("Normal SaaS Market", summary="Standard growth")

    # Searching '50%' must only match literal '50%' and NOT '500'
    hits_pct = store.list_conversations(search="50%")
    assert len(hits_pct) == 1
    assert hits_pct[0]["title"] == "Growth 50% Target"

    # Searching pure '%' must ONLY match the record containing literal '%'
    hits_only_pct = store.list_conversations(search="%")
    assert len(hits_only_pct) == 1
    assert hits_only_pct[0]["title"] == "Growth 50% Target"

    # Searching pure '_' must NOT match any record
    hits_under = store.list_conversations(search="_")
    assert len(hits_under) == 0
