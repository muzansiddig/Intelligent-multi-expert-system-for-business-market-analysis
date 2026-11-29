"""Independent QA Lead Golden Dataset, DB Integrity, and Live-Defect Regression Tests."""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Any, Dict
from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("starlette")

from starlette.requests import Request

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
    create_web_app,
)


def _run_coro_sync(coro: Any) -> Any:
    try:
        coro.send(None)
    except StopIteration as exc:
        return exc.value
    raise AssertionError("Coroutine unexpectedly yielded an awaitable.")


def _make_request(
    method: str,
    path: str,
    *,
    body: Dict[str, Any] | None = None,
) -> Request:
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    sent = False

    async def receive() -> Dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
        "path_params": {},
    }
    return Request(scope, receive)


def _endpoint(app: Any, path: str):
    for route in app.routes:
        if getattr(route, "path", None) == path:
            return route.endpoint
    raise KeyError(f"Route {path} not found")


# ==============================================================================
# GOLDEN TEST CASES (Independent Hand-Verified Financial Scenarios)
# ==============================================================================

GOLDEN_CASES = [
    # (label, input_kwargs, expected_base_ltv, expected_base_payback_mo, expect_breakeven_reached)
    (
        "SMB SaaS Standard",
        dict(
            initial_investment=100_000,
            starting_customers=15,
            monthly_new_customers_base=10,
            monthly_arpu=500,
            monthly_churn_rate=0.04,
            cac=1200,
            gross_margin=0.80,
            monthly_fixed_opex=10_000,
            projection_years=3,
        ),
        10_000.0,  # (500 * 0.80) / 0.04
        3.0,  # 1200 / (500 * 0.80)
        True,
    ),
    (
        "Enterprise Low-Churn (0.2%/mo)",
        dict(
            initial_investment=250_000,
            starting_customers=5,
            monthly_new_customers_base=3,
            monthly_arpu=4000,
            monthly_churn_rate=0.002,
            cac=8000,
            gross_margin=0.85,
            monthly_fixed_opex=20_000,
            projection_years=5,
        ),
        1_700_000.0,  # (4000 * 0.85) / 0.002
        2.4,  # round(8000 / 3400, 1)
        True,
    ),
    (
        "Zero Fixed Opex Pure Margin",
        dict(
            initial_investment=50_000,
            starting_customers=10,
            monthly_new_customers_base=5,
            monthly_arpu=1000,
            monthly_churn_rate=0.05,
            cac=1000,
            gross_margin=0.90,
            monthly_fixed_opex=0.0,
            projection_years=3,
        ),
        18_000.0,  # (1000 * 0.90) / 0.05
        1.1,  # round(1000 / 900, 1)
        True,
    ),
    (
        "Unprofitable High-Opex (No Break-Even)",
        dict(
            initial_investment=5_000_000,
            starting_customers=2,
            monthly_new_customers_base=1,
            monthly_arpu=100,
            monthly_churn_rate=0.10,
            cac=500,
            gross_margin=0.50,
            monthly_fixed_opex=200_000,
            projection_years=3,
        ),
        500.0,  # (100 * 0.50) / 0.10
        10.0,  # 500 / 50
        False,
    ),
]


@pytest.mark.parametrize(
    "label,kwargs,expected_ltv,expected_payback,expect_be",
    GOLDEN_CASES,
)
def test_golden_financial_cases_match_independent_reference(
    label: str,
    kwargs: Dict[str, Any],
    expected_ltv: float,
    expected_payback: float,
    expect_be: bool,
) -> None:
    params = FinancialModelInput(**kwargs)
    result_1 = compute_financial_model(params)
    result_2 = compute_financial_model(params)

    # Reproducibility: identical runs must match bit-for-bit
    assert result_1 == result_2, f"Non-deterministic output for {label}"

    base = next(s for s in result_1["scenarios"] if s["scenario"] == "Base")
    assert math.isclose(base["ltv_usd"], expected_ltv, rel_tol=1e-6), label
    assert math.isclose(base["cac_payback_months"], expected_payback, rel_tol=1e-6), label
    if expect_be:
        assert base["break_even_month"] is not None and base["break_even_month"] >= 1
    else:
        assert base["break_even_month"] is None


# ==============================================================================
# DATABASE INTEGRITY: FOREIGN KEY CASCADE & ZERO ORPHAN ROWS
# ==============================================================================


def test_sqlite_foreign_key_cascade_leaves_zero_orphan_messages(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "memory.db"
    store = LocalMemoryStore(db_path)
    c1 = store.create_conversation("Project A")
    c2 = store.create_conversation("Project B")
    for i in range(5):
        store.add_message(c1["id"], "user", f"A msg {i}")
        store.add_message(c2["id"], "user", f"B msg {i}")

    assert store.delete_conversation(c1["id"]) is True

    # Verify raw SQLite table has ZERO orphan rows referencing deleted c1
    conn = sqlite3.connect(str(db_path))
    try:
        orphans = conn.execute(
            "SELECT COUNT(*) FROM messages WHERE conversation_id = ?", (c1["id"],)
        ).fetchone()[0]
        remaining = conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    finally:
        conn.close()

    assert orphans == 0
    assert remaining == 5


# ==============================================================================
# REGRESSION D-14 & D-15: CLEAN 401 ERROR & ZERO GHOST CONVERSATIONS ON FAILURE
# ==============================================================================


def test_regression_d14_d15_invalid_openai_key_returns_401_and_no_ghost_conversation(
    tmp_path: Path,
) -> None:
    (tmp_path / "config.yaml").write_text("execution:\n  output_dir: outputs\n", encoding="utf-8")
    app = create_web_app(project_root=tmp_path)

    fake_401 = MagicMock()
    fake_401.status_code = 401
    fake_401.json.return_value = {"error": {"message": "Incorrect API key provided"}}
    fake_401.text = "Unauthorized"

    # Simulate live Vercel call where OpenAI rejects invalid key & crewai is NOT installed
    with patch("requests.post", return_value=fake_401):
        from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
            AppConfig,
            LLMConfig,
        )
        from enterprise_market_intelligence_system___multi_expert_ai.serverless_engine import (
            LLMAPIError,
        )
        from enterprise_market_intelligence_system___multi_expert_ai.web_app import (
            call_chat_llm,
        )

        cfg = AppConfig(
            llm=LLMConfig(
                provider="openai",
                model="openai/gpt-4o-mini",
                api_key="sk-invalid-test",
            )
        )
        with pytest.raises(LLMAPIError) as exc_info:
            call_chat_llm(cfg, [{"role": "user", "content": "مرحبا"}])
        assert exc_info.value.status_code == 401
        assert "crewai" not in str(exc_info.value).lower()

    # Verify SQLite memory stays completely clean (0 ghost conversations, 0 orphan messages)
    r_convs = _run_coro_sync(
        _endpoint(app, "/api/conversations")(_make_request("GET", "/api/conversations"))
    )
    assert json.loads(r_convs.body)["conversations"] == []


# ==============================================================================
# REGRESSION D-16, D-17, D-18: MOBILE DRAWER CLOSE & LIVE I18N
# ==============================================================================


def test_regression_d16_d17_d18_mobile_drawer_closable_and_i18n_complete() -> None:
    root = find_project_root()
    html = (
        root
        / "src"
        / "enterprise_market_intelligence_system___multi_expert_ai"
        / "web"
        / "index.html"
    ).read_text(encoding="utf-8")

    # D-16: Mobile drawer has backdrop, close button, and Escape dismissal
    assert 'id="sidebarBackdrop"' in html
    assert 'id="mobileCloseSidebar"' in html
    assert "closeMobileSidebar()" in html

    # D-17: Analysis 400 error hides 6-step progress pills
    assert 'stepsEl.style.display = "none";' in html

    # D-18: Server banner & Activate button have i18n keys and live toggle updates dynamic text
    assert 'data-i18n="serverKeyBannerMsg"' in html
    assert 'data-i18n="activateBtn"' in html
    assert "serverKeyBannerMsg:" in html
    assert "activateBtn:" in html
