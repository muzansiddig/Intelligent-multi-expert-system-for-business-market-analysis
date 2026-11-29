"""Comprehensive Functional & Non-Functional QA Test Suite.

Covers:
  - Result Quality & Accuracy (code-leak detection, placeholder detection, Arabic/English scoring)
  - Reliability & Fault Tolerance (network failures, invalid inputs, malformed config, 400/404 handling)
  - Dependability & Data Integrity (SQLite WAL mode, 10-thread concurrent load test, .env preservation)
  - Scalability & Resource Bounds (RAM caps on JOBS & stream buffer, concurrency throttling 429, latency SLAs)
  - Security, Privacy & Observability (health endpoint, path traversal, zero secret leakage, telemetry opt-out)
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import time
from pathlib import Path
from typing import Any, Dict
from unittest.mock import patch

import pytest
import requests
import yaml
from pydantic import ValidationError

pytest.importorskip("starlette")

from starlette.requests import Request

from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
    AppConfig,
    LLMConfig,
    QualityAssuranceConfig,
    check_environment,
    find_project_root,
    load_app_config,
    save_env_key,
)
from enterprise_market_intelligence_system___multi_expert_ai.memory_store import (
    LocalMemoryStore,
)
from enterprise_market_intelligence_system___multi_expert_ai.quality_assurance import (
    audit_single_output,
    build_task_guardrail,
    run_quality_audit,
)
from enterprise_market_intelligence_system___multi_expert_ai.tools.financial_calculator_tool import (
    FinancialModelInput,
    compute_financial_model,
)
from enterprise_market_intelligence_system___multi_expert_ai.tools.web_scraper_tool import (
    SafeWebScraperTool,
)
from enterprise_market_intelligence_system___multi_expert_ai.tools.web_search_tool import (
    FreeWebSearchTool,
)
from enterprise_market_intelligence_system___multi_expert_ai.web_app import (
    JOBS,
    JOBS_LOCK,
    MAX_CONCURRENT_ANALYSES,
    MAX_STORED_JOBS,
    MAX_STREAM_CHARS,
    AnalysisJob,
    _prune_old_jobs_locked,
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
    query: str = "",
    path_params: Dict[str, str] | None = None,
    body: Any = None,
    raw_bytes: bytes | None = None,
) -> Request:
    if raw_bytes is not None:
        raw_body = raw_bytes
    elif body is not None:
        raw_body = json.dumps(body).encode("utf-8")
    else:
        raw_body = b""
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
        "query_string": query.encode("utf-8"),
        "headers": [(b"content-type", b"application/json")],
        "path_params": path_params or {},
    }
    return Request(scope, receive)


def _endpoint(app: Any, path: str):
    for route in app.routes:
        if getattr(route, "path", None) == path:
            return route.endpoint
    raise KeyError(f"Route {path} not found")


# ==============================================================================
# 1. FUNCTIONAL & RESULT QUALITY TESTS
# ==============================================================================


def test_qa_rejects_code_leaks_placeholders_and_tool_errors() -> None:
    qa_cfg = QualityAssuranceConfig(min_word_count=40)
    guardrail = build_task_guardrail("strategic_market_intelligence", qa_cfg)

    # Defect 1: Report leaks Python/pandas code block
    code_leak_report = (
        "# Market Analysis\nTAM is $15.6 billion with 10% CAGR across top 3 segment priorities. "
        "Competitor SWOT covers top players, entry risk mitigation, and recommendations.\n"
        "```python\nimport pandas as pd\ndf = pd.DataFrame()\n```\n"
        "Sources: https://example.com/report\n" + ("Detailed market insight. " * 20)
    )
    ok, feedback = guardrail(code_leak_report)
    assert ok is False
    assert "code" in feedback.lower()

    # Defect 2: Report contains lazy '...' truncation
    truncated_report = (
        "# Market Analysis\nTAM is $15.6 billion with 10% CAGR across top 3 segment priorities. "
        "Competitor SWOT covers top players, entry risk mitigation, and recommendations.\n"
        "...\n"
        "Sources: https://example.com/report\n" + ("Detailed market insight. " * 20)
    )
    ok2, feedback2 = guardrail(truncated_report)
    assert ok2 is False
    assert "placeholder" in feedback2.lower() or "ellipsis" in feedback2.lower()

    # Defect 3: Report copies tool error verbatim
    tool_error_report = (
        "# Market Analysis\nTAM is $15.6 billion with 10% CAGR across segment priorities. "
        "Competitor SWOT and entry risk recommendations.\n"
        "No live web search results were returned for query: 'hi'.\n"
        "Sources: https://example.com/report\n" + ("Detailed market insight. " * 20)
    )
    ok3, feedback3 = guardrail(tool_error_report)
    assert ok3 is False
    assert "tool error" in feedback3.lower() or "placeholder" in feedback3.lower()

    audit_bad = audit_single_output("strategic_market_intelligence", code_leak_report, qa_cfg)
    assert audit_bad["has_code_leak"] is True
    assert audit_bad["quality_score"] <= 65


def test_qa_accepts_high_quality_arabic_reports_with_full_score() -> None:
    qa_cfg = QualityAssuranceConfig(min_word_count=30)
    pad = "تحليل استراتيجي معمق مبني على معطيات السوق وتوقعات النمو الفعلية في المنطقة. " * 8
    arabic_reports = {
        "strategic_market_intelligence": (
            f"# تحليل السوق\nحجم السوق يبلغ 2.5 مليار دولار مع معدل نمو 12% وتجزئة السوق إلى 3 شرائح رئيسية. "
            f"تحليل المنافسين ونقاط القوة والضعف والمخاطر وتوصيات الدخول. المصادر: https://example.com/ar\n{pad}"
        ),
        "growth_marketing_strategy": (
            f"# خطة التسويق\nقنوات الاستحواذ الرقمية وحملات التسويق عبر المحتوى والحسابات المستهدفة "
            f"مع رسالة القيمة ومؤشرات التحويل وخطة إطلاق خلال 90 يوم.\n{pad}"
        ),
        "financial_modeling_revenue_optimization": (
            f"# النموذج المالي\nسيناريو متحفظ وأساسي ومتفائل لإيرادات 5 سنوات بقيمة 1.5 مليون دولار "
            f"وقيمة العميل LTV وتكلفة الاستحواذ CAC ونقطة التعادل في الشهر 9 ومعدل العائد 320%.\n{pad}"
        ),
        "advanced_sales_intelligence_execution": (
            f"# خطة المبيعات\nقاعدة 25 شركة من العملاء المحتملين وخريطة صناع القرار والمدير التنفيذي "
            f"وحملات التواصل والرد على اعتراضات المبيعات.\n{pad}"
        ),
        "technical_solutions_integration_architecture": (
            f"# الدليل التقني\nالبنية التقنية وتكامل الأنظمة البرمجية وفرص الأتمتة والأمان وقابلية التوسع "
            f"والجدوى خلال المرحلة 1 والمرحلة 2.\n{pad}"
        ),
        "operational_excellence_feedback_integration": (
            f"# خطة التشغيل\nمواءمة استراتيجية السوق وحملات التسويق والميزانية المالية وخطة المبيعات "
            f"والتكامل التقني ضمن خارطة تنفيذ في الربع 1 والربع 2 مع مؤشرات الأداء والتغذية الراجعة.\n{pad}"
        ),
    }
    audit = run_quality_audit(arabic_reports, qa_cfg)
    assert audit["overall_passed"] is True
    assert audit["average_quality_score"] == 100.0
    assert all(audit["pillars"].values())


def test_task_dependency_dag_is_acyclic_and_complete() -> None:
    root = find_project_root()
    tasks_path = (
        root
        / "src"
        / "enterprise_market_intelligence_system___multi_expert_ai"
        / "config"
        / "tasks.yaml"
    )
    tasks = yaml.safe_load(tasks_path.read_text(encoding="utf-8"))
    order = list(tasks.keys())

    # Every dependency must appear earlier in sequential order (guarantees DAG, no cycles)
    for idx, task_name in enumerate(order):
        for dep in tasks[task_name].get("context", []):
            assert dep in tasks
            assert order.index(dep) < idx, f"Task {task_name} depends on later task {dep}"

    # Final COO task must integrate all 5 upstream tasks
    coo_deps = set(tasks["operational_excellence_feedback_integration"]["context"])
    assert coo_deps == set(order[:-1])


def test_financial_calculator_rejects_invalid_inputs() -> None:
    with pytest.raises(ValidationError):
        FinancialModelInput(
            initial_investment=-1000,
            monthly_new_customers_base=5,
            monthly_arpu=500,
            cac=1000,
        )
    with pytest.raises(ValidationError):
        FinancialModelInput(
            initial_investment=10_000,
            monthly_new_customers_base=0,
            monthly_arpu=500,
            cac=1000,
        )


# ==============================================================================
# 2. RELIABILITY & FAULT TOLERANCE TESTS (الموثوقية وتحمّل الأخطاء)
# ==============================================================================


def test_tools_degrade_gracefully_on_network_outage() -> None:
    search = FreeWebSearchTool()
    with (
        patch(
            "enterprise_market_intelligence_system___multi_expert_ai.tools.web_search_tool._search_via_ddgs_package",
            side_effect=RuntimeError("DNS offline"),
        ),
        patch("requests.post", side_effect=requests.ConnectionError("No internet")),
    ):
        res = search._run("saas market size")
        assert "Web search unavailable" in res

    scraper = SafeWebScraperTool()
    with patch("requests.get", side_effect=requests.Timeout("Timed out")):
        res2 = scraper._run("https://example.com")
        assert "Could not scrape" in res2


def test_malformed_config_yaml_and_missing_openai_key_handled_safely(
    tmp_path: Path,
) -> None:
    empty_cfg = tmp_path / "config.yaml"
    empty_cfg.write_text("", encoding="utf-8")
    loaded = load_app_config(empty_cfg)
    assert loaded.defaults.market == "Digital Marketing Agencies"

    with patch.dict("os.environ", {}, clear=True):
        cfg = AppConfig(llm=LLMConfig(provider="openai", model="openai/gpt-4o-mini"))
        env = check_environment(cfg)
        assert env["llm_ready"] is False
        assert "OPENAI_API_KEY" in env["llm_note"]


def test_web_api_reliability_invalid_inputs_and_trivial_greetings(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text("execution:\n  output_dir: outputs\n", encoding="utf-8")
    app = create_web_app(project_root=tmp_path)

    # Invalid JSON -> 400
    r_bad_json = _run_coro_sync(
        _endpoint(app, "/api/analyze")(
            _make_request("POST", "/api/analyze", raw_bytes=b"{not-valid-json")
        )
    )
    assert r_bad_json.status_code == 400

    # Trivial greetings rejected cleanly before spawning 6 heavy agents
    for greeting in ("hi", "hello", "مرحبا", "a"):
        with patch(
            "enterprise_market_intelligence_system___multi_expert_ai.web_app.check_environment",
            return_value={"llm_ready": True, "llm_note": "OK"},
        ):
            r_greet = _run_coro_sync(
                _endpoint(app, "/api/analyze")(
                    _make_request("POST", "/api/analyze", body={"prompt": greeting})
                )
            )
            assert r_greet.status_code == 400

    # Missing job / conversation -> 404
    r_404_job = _run_coro_sync(
        _endpoint(app, "/api/jobs/{job_id}")(
            _make_request("GET", "/api/jobs/nonexistent", path_params={"job_id": "nonexistent"})
        )
    )
    assert r_404_job.status_code == 404

    r_404_conv = _run_coro_sync(
        _endpoint(app, "/api/conversations/{conv_id}")(
            _make_request("GET", "/api/conversations/missing", path_params={"conv_id": "missing"})
        )
    )
    assert r_404_conv.status_code == 404


# ==============================================================================
# 3. DEPENDABILITY & DATA INTEGRITY TESTS (الاعتمادية وسلامة البيانات)
# ==============================================================================


def test_sqlite_wal_and_multithreaded_concurrency_integrity(tmp_path: Path) -> None:
    store = LocalMemoryStore(tmp_path / "data" / "memory.db")
    health = store.health_check()
    assert health["ok"] is True
    assert health["journal_mode"].lower() == "wal"

    conv = store.create_conversation("Stress Test Project", market="FinTech", region="Global")

    def worker(worker_id: int) -> None:
        for i in range(10):
            store.add_message(conv["id"], "user", f"msg from worker {worker_id} #{i}")
            _ = store.list_conversations(limit=5)

    # 10 concurrent threads writing 100 messages total with interleaved reads
    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(worker, w) for w in range(10)]
        for fut in futures:
            fut.result()

    loaded = store.get_conversation(conv["id"])
    assert loaded is not None
    assert len(loaded["messages"]) == 100
    assert store.health_check()["ok"] is True


def test_save_env_key_preserves_existing_unrelated_keys(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("EXISTING_KEY=keep_me\nOPENAI_API_KEY=old_val\n", encoding="utf-8")
    with patch.dict("os.environ", {}, clear=False):
        save_env_key(tmp_path, "OPENAI_API_KEY", "sk-new-val")
    text = env_file.read_text(encoding="utf-8")
    assert "EXISTING_KEY=keep_me" in text
    assert "OPENAI_API_KEY=sk-new-val" in text
    assert "old_val" not in text


# ==============================================================================
# 4. SCALABILITY, RESOURCE BOUNDS & PERFORMANCE SLAs (قابلية التوسع والأداء)
# ==============================================================================


def test_memory_bounds_job_eviction_and_stream_cap() -> None:
    # Stream buffer cap test
    job = AnalysisJob(
        job_id="stream_cap_test",
        conversation_id="c1",
        inputs={"target_market": "SaaS"},
        model="ollama/llama3.2",
        fast=True,
    )
    for _ in range(30):
        job.append_chunk("strategic_market_intelligence", "A" * 5000)
    total_buffered = sum(len(c) for c in job.stream_chunks)
    assert total_buffered <= MAX_STREAM_CHARS

    # In-memory JOBS eviction cap test
    with JOBS_LOCK:
        saved_jobs = dict(JOBS)
        JOBS.clear()
        try:
            for i in range(MAX_STORED_JOBS + 25):
                JOBS[f"done_{i}"] = AnalysisJob(
                    job_id=f"done_{i}",
                    conversation_id=f"c_{i}",
                    inputs={},
                    model="ollama/llama3.2",
                    fast=True,
                    status="completed",
                )
            _prune_old_jobs_locked()
            assert len(JOBS) <= MAX_STORED_JOBS
        finally:
            JOBS.clear()
            JOBS.update(saved_jobs)


def test_concurrent_analysis_throttling_returns_429(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text("execution:\n  output_dir: outputs\n", encoding="utf-8")
    app = create_web_app(project_root=tmp_path)

    with JOBS_LOCK:
        saved_jobs = dict(JOBS)
        JOBS.clear()
        for i in range(MAX_CONCURRENT_ANALYSES):
            JOBS[f"busy_{i}"] = AnalysisJob(
                job_id=f"busy_{i}",
                conversation_id=f"c_{i}",
                inputs={},
                model="ollama/llama3.2",
                fast=True,
                status="running",
            )

    try:
        with patch(
            "enterprise_market_intelligence_system___multi_expert_ai.web_app.check_environment",
            return_value={"llm_ready": True, "llm_note": "OK"},
        ):
            r_busy = _run_coro_sync(
                _endpoint(app, "/api/analyze")(
                    _make_request(
                        "POST",
                        "/api/analyze",
                        body={"prompt": "B2B Cloud Security Platforms"},
                    )
                )
            )
        assert r_busy.status_code == 429
    finally:
        with JOBS_LOCK:
            JOBS.clear()
            JOBS.update(saved_jobs)


def test_performance_latency_slas(tmp_path: Path) -> None:
    # 1. Financial model computation < 50ms
    t0 = time.perf_counter()
    compute_financial_model(
        FinancialModelInput(
            initial_investment=150_000,
            monthly_new_customers_base=10,
            monthly_arpu=1500,
            cac=3000,
            projection_years=5,
        )
    )
    assert (time.perf_counter() - t0) < 0.05

    # 2. SQLite search across 100 conversations < 100ms
    store = LocalMemoryStore(tmp_path / "perf.db")
    for i in range(100):
        store.create_conversation(f"Market Project #{i}", summary=f"Summary text {i}")
    t1 = time.perf_counter()
    hits = store.list_conversations(search="Project #99")
    assert (time.perf_counter() - t1) < 0.10
    assert len(hits) == 1


# ==============================================================================
# 5. OBSERVABILITY & PRIVACY TESTS (المراقبة والخصوصية)
# ==============================================================================


def test_health_endpoint_and_telemetry_privacy_defaults(tmp_path: Path) -> None:
    assert os.getenv("CREWAI_DISABLE_TELEMETRY") == "true"
    assert os.getenv("OTEL_SDK_DISABLED") == "true"

    (tmp_path / "config.yaml").write_text("execution:\n  output_dir: outputs\n", encoding="utf-8")
    app = create_web_app(project_root=tmp_path)
    with patch(
        "enterprise_market_intelligence_system___multi_expert_ai.web_app.check_environment",
        return_value={"llm_ready": True, "resolved_model": "ollama/llama3.2"},
    ):
        r_health = _run_coro_sync(
            _endpoint(app, "/api/health")(_make_request("GET", "/api/health"))
        )
    assert r_health.status_code == 200
    data = json.loads(r_health.body)
    assert data["status"] == "healthy"
    assert data["memory_db"]["ok"] is True
    assert data["memory_db"]["journal_mode"].lower() == "wal"
    assert data["jobs"]["max_concurrent"] == MAX_CONCURRENT_ANALYSES


def test_ssrf_protection_blocks_private_loopback_and_metadata_urls() -> None:
    scraper = SafeWebScraperTool()
    for unsafe_url in (
        "http://127.0.0.1:11434/api/tags",
        "http://localhost:8000/api/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/admin",
        "http://192.168.1.1/",
        "file:///etc/passwd",
    ):
        result = scraper._run(unsafe_url)
        assert "Blocked" in result or "Invalid URL" in result, f"Failed to block {unsafe_url}"


def test_oversized_payload_returns_413_and_security_headers_configured(tmp_path: Path) -> None:
    from enterprise_market_intelligence_system___multi_expert_ai.web_app import (
        MAX_MESSAGE_CHARS,
        SECURITY_HEADERS,
    )

    assert SECURITY_HEADERS["X-Content-Type-Options"] == "nosniff"
    assert SECURITY_HEADERS["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" in SECURITY_HEADERS

    (tmp_path / "config.yaml").write_text("execution:\n  output_dir: outputs\n", encoding="utf-8")
    app = create_web_app(project_root=tmp_path)
    assert any(m.cls.__name__ == "SecurityHeadersMiddleware" for m in app.user_middleware)

    huge = "x" * (MAX_MESSAGE_CHARS + 50)
    r_chat_big = _run_coro_sync(
        _endpoint(app, "/api/chat")(_make_request("POST", "/api/chat", body={"message": huge}))
    )
    assert r_chat_big.status_code == 413

    with patch(
        "enterprise_market_intelligence_system___multi_expert_ai.web_app.check_environment",
        return_value={"llm_ready": True, "llm_note": "OK"},
    ):
        r_analyze_big = _run_coro_sync(
            _endpoint(app, "/api/analyze")(
                _make_request("POST", "/api/analyze", body={"prompt": huge})
            )
        )
    assert r_analyze_big.status_code == 413


def test_ux_accessibility_and_markdown_table_support() -> None:
    root = find_project_root()
    html = (
        root
        / "src"
        / "enterprise_market_intelligence_system___multi_expert_ai"
        / "web"
        / "index.html"
    ).read_text(encoding="utf-8")
    assert "<main " in html
    assert 'role="dialog"' in html
    assert 'aria-modal="true"' in html
    assert 'aria-live="polite"' in html
    assert ":focus-visible" in html
    assert "prefers-reduced-motion" in html
    assert '"Escape"' in html
    assert "renderMarkdownTables" in html
    assert "<table><thead><tr>" in html
    assert "codeEditor" not in html
