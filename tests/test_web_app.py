"""Tests for the dedicated Chatbot Web UI, local SQLite memory, reports, and OpenAI option."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict
from unittest.mock import patch

import pytest

pytest.importorskip("starlette")

from starlette.requests import Request

from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
    load_app_config,
)
from enterprise_market_intelligence_system___multi_expert_ai.memory_store import (
    LocalMemoryStore,
)
from enterprise_market_intelligence_system___multi_expert_ai.web_app import (
    _safe_resolve_under,
    create_web_app,
    parse_simple_user_request,
)


def _run_coro_sync(coro: Any) -> Any:
    """Drive a simple async handler to completion without requiring a socket-backed loop."""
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


def test_parse_simple_arabic_prompt_auto_detects_arabic() -> None:
    cfg = load_app_config()
    inputs = parse_simple_user_request(
        {"prompt": "أريد تحليل سوق متاجر العطور الإلكترونية في السعودية"},
        cfg,
    )
    assert "متاجر العطور" in inputs["target_market"]
    assert "Arabic" in inputs["output_language"]


def test_local_sqlite_memory_persists_across_restarts(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "memory.db"
    store1 = LocalMemoryStore(db_path)

    c1 = store1.create_conversation(
        "متجر عطور في السعودية",
        market="Perfume E-commerce",
        region="Saudi Arabia",
        summary="TAM is $2.5B with strong online demand.",
    )
    store1.add_message(c1["id"], "user", "أريد دراسة سوق العطور")
    store1.add_message(c1["id"], "assistant", "سوق العطور ينمو بنسبة 12% سنوياً.")

    c2 = store1.create_conversation(
        "وكالة تسويق رقمي",
        market="Digital Marketing",
        region="GCC",
    )

    # Re-open SQLite DB simulating app/device restart
    store2 = LocalMemoryStore(db_path)
    all_convs = store2.list_conversations()
    assert len(all_convs) == 2

    loaded = store2.get_conversation(c1["id"])
    assert loaded is not None
    assert len(loaded["messages"]) == 2

    # Memory context for c2 must remember c1 from previous transactions on this device
    ctx = store2.build_memory_context(c2["id"])
    assert "متجر عطور في السعودية" in ctx
    assert "TAM is $2.5B" in ctx

    # Search and delete
    found = store2.list_conversations(search="عطور")
    assert len(found) == 1 and found[0]["id"] == c1["id"]
    assert store2.delete_conversation(c1["id"]) is True
    assert len(store2.list_conversations()) == 1


def test_safe_resolve_blocks_traversal_and_env(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("SECRET=1", encoding="utf-8")
    with pytest.raises(ValueError):
        _safe_resolve_under(tmp_path, ".env")
    with pytest.raises(ValueError):
        _safe_resolve_under(tmp_path, "../outside.txt")


def test_chatbot_web_app_routes_memory_and_openai_option(tmp_path: Path) -> None:
    (tmp_path / "config.yaml").write_text(
        "defaults:\n  market: Test Market\nexecution:\n  output_dir: outputs\n",
        encoding="utf-8",
    )
    run_dir = tmp_path / "outputs" / "demo_run_20261129_100000"
    run_dir.mkdir(parents=True)
    (run_dir / "01_market_analysis_report.md").write_text(
        "# Market Report\nStrong B2B growth.\n", encoding="utf-8"
    )

    app = create_web_app(project_root=tmp_path)

    # 1. Home page is a pure code-free chatbot UI
    r_home = _run_coro_sync(_endpoint(app, "/")(_make_request("GET", "/")))
    html = r_home.body.decode("utf-8")
    assert r_home.status_code == 200
    assert "مستشار الأعمال الذكي" in html
    assert "codeEditor" not in html
    assert "historyList" in html

    # 2. Existing outputs folder is auto-synced into local memory conversations
    r_convs = _run_coro_sync(
        _endpoint(app, "/api/conversations")(_make_request("GET", "/api/conversations"))
    )
    assert r_convs.status_code == 200
    convs = json.loads(r_convs.body)["conversations"]
    assert len(convs) == 1
    assert convs[0]["run_id"] == "demo_run_20261129_100000"
    assert len(convs[0]["files"]) == 1

    # 3. Conversation detail & report reading + path traversal block
    conv_id = convs[0]["id"]
    r_detail = _run_coro_sync(
        _endpoint(app, "/api/conversations/{conv_id}")(
            _make_request(
                "GET",
                f"/api/conversations/{conv_id}",
                path_params={"conv_id": conv_id},
            )
        )
    )
    assert r_detail.status_code == 200
    assert len(json.loads(r_detail.body)["messages"]) == 1

    run_file_ep = _endpoint(app, "/api/runs/{run_id}/file")
    r_rep = _run_coro_sync(
        run_file_ep(
            _make_request(
                "GET",
                "/api/runs/demo_run_20261129_100000/file",
                query="name=01_market_analysis_report.md",
                path_params={"run_id": "demo_run_20261129_100000"},
            )
        )
    )
    assert r_rep.status_code == 200
    assert "Strong B2B growth" in json.loads(r_rep.body)["content"]

    r_bad = _run_coro_sync(
        run_file_ep(
            _make_request(
                "GET",
                "/api/runs/demo_run_20261129_100000/file",
                query="name=../../config.yaml",
                path_params={"run_id": "demo_run_20261129_100000"},
            )
        )
    )
    assert r_bad.status_code == 400

    # 4. Optional OpenAI key saving + analysis start with non-leakage check
    with patch.dict("os.environ", {}, clear=False):
        r_save_key = _run_coro_sync(
            _endpoint(app, "/api/settings/openai")(
                _make_request(
                    "POST",
                    "/api/settings/openai",
                    body={"api_key": "sk-test-secret-456"},
                )
            )
        )
        assert r_save_key.status_code == 200
        assert "OPENAI_API_KEY=sk-test-secret-456" in (tmp_path / ".env").read_text(
            encoding="utf-8"
        )

        with patch(
            "enterprise_market_intelligence_system___multi_expert_ai.web_app.execute_analysis",
            return_value={
                "output_dir": str(run_dir),
                "summary_path": str(run_dir / "01_market_analysis_report.md"),
                "qa_path": str(run_dir / "qa_validation_report.json"),
                "audit": {"overall_passed": True, "passed_tasks": 6, "total_tasks": 6},
            },
        ):
            r_openai = _run_coro_sync(
                _endpoint(app, "/api/analyze")(
                    _make_request(
                        "POST",
                        "/api/analyze",
                        body={
                            "prompt": "متجر إلكتروني للعطور في الخليج",
                            "provider": "openai",
                            "model": "openai/gpt-4o-mini",
                            "openai_api_key": "sk-test-secret-456",
                        },
                    )
                )
            )
        assert r_openai.status_code == 202
        job_data = json.loads(r_openai.body)
        assert job_data["model"] == "openai/gpt-4o-mini"
        assert job_data["conversation_id"]
        assert "sk-test-secret-456" not in r_openai.body.decode("utf-8")
