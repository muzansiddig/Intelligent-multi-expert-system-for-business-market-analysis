"""Tests for configuration loading, CLI argument parsing, and YAML prompt integrity."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import yaml

from enterprise_market_intelligence_system___multi_expert_ai.config_loader import (
    LLMConfig,
    find_project_root,
    load_app_config,
    pick_best_ollama_model,
    resolve_model_spec,
    slugify,
)
from enterprise_market_intelligence_system___multi_expert_ai.main import (
    prepare_runtime,
)
from enterprise_market_intelligence_system___multi_expert_ai.quality_assurance import (
    REPORT_FILES,
)


def test_load_root_config_yaml() -> None:
    root = find_project_root()
    cfg = load_app_config(root / "config.yaml")
    assert cfg.defaults.market == "Digital Marketing Agencies"
    assert cfg.defaults.region == "North America"
    assert cfg.llm.model == "auto"
    assert cfg.tools.web_search_enabled is True
    assert cfg.tools.financial_calculator_enabled is True
    assert cfg.quality_assurance.enabled is True


def test_cli_parses_readme_basic_usage() -> None:
    app_cfg, inputs, args = prepare_runtime(
        ["--market", "Digital Marketing Agencies", "--region", "North America"]
    )
    assert inputs["target_market"] == "Digital Marketing Agencies"
    assert inputs["region"] == "North America"
    assert inputs["timeframe"] == app_cfg.defaults.timeframe
    assert inputs["focus"] == app_cfg.defaults.focus
    assert args.check_env is False


def test_cli_parses_readme_advanced_usage(tmp_path: Path) -> None:
    app_cfg, inputs, _ = prepare_runtime(
        [
            "--market",
            "SaaS Companies",
            "--region",
            "Global",
            "--timeframe",
            "2024-2025",
            "--focus",
            "B2B Enterprise",
            "--model",
            "ollama/qwen2.5:7b",
            "--output-dir",
            str(tmp_path),
            "--no-qa",
        ]
    )
    assert inputs["target_market"] == "SaaS Companies"
    assert inputs["region"] == "Global"
    assert inputs["timeframe"] == "2024-2025"
    assert inputs["focus"] == "B2B Enterprise"
    assert "English" in inputs["output_language"]
    assert app_cfg.llm.model == "ollama/qwen2.5:7b"
    assert app_cfg.execution.output_dir == str(tmp_path)
    assert app_cfg.quality_assurance.enabled is False


def test_resolve_model_prefers_local_ollama_when_available() -> None:
    with (
        patch.dict("os.environ", {}, clear=True),
        patch(
            "enterprise_market_intelligence_system___multi_expert_ai.config_loader.list_ollama_models",
            return_value=["nomic-embed-text:latest", "llama3.2:latest", "mistral:latest"],
        ),
    ):
        assert pick_best_ollama_model(["mistral:latest", "llama3.2:latest"]) == "llama3.2:latest"
        spec = resolve_model_spec(LLMConfig(model="auto"))
        assert spec["model"] == "ollama/llama3.2:latest"
        assert spec["source"] == "ollama:auto-detected"
        assert "base_url" in spec


def test_resolve_model_falls_back_to_cloud_key_when_ollama_absent() -> None:
    with (
        patch.dict("os.environ", {"GROQ_API_KEY": "test-key"}, clear=True),
        patch(
            "enterprise_market_intelligence_system___multi_expert_ai.config_loader.list_ollama_models",
            return_value=[],
        ),
    ):
        spec = resolve_model_spec(LLMConfig(model="auto"))
        assert spec["model"] == "groq/llama-3.3-70b-versatile"
        assert spec["source"] == "env:GROQ_API_KEY"


def test_agents_and_tasks_yaml_interpolate_all_inputs() -> None:
    root = find_project_root()
    pkg_dir = root / "src" / "enterprise_market_intelligence_system___multi_expert_ai"
    agents = yaml.safe_load((pkg_dir / "config" / "agents.yaml").read_text(encoding="utf-8"))
    tasks = yaml.safe_load((pkg_dir / "config" / "tasks.yaml").read_text(encoding="utf-8"))

    sample_inputs = {
        "target_market": "SaaS Companies",
        "region": "Global",
        "timeframe": "2025-2026",
        "focus": "B2B Enterprise",
        "output_language": "English",
    }

    assert len(agents) == 6
    assert len(tasks) == 6
    assert set(tasks.keys()) == set(REPORT_FILES.keys())

    for agent_name, agent_cfg in agents.items():
        for field in ("role", "goal", "backstory"):
            rendered = agent_cfg[field].format(**sample_inputs)
            assert "{" not in rendered, f"Unresolved placeholder in agent {agent_name}.{field}"

    for task_name, task_cfg in tasks.items():
        assert task_cfg["agent"] in agents
        for ctx in task_cfg.get("context", []):
            assert ctx in tasks
        for field in ("description", "expected_output"):
            rendered = task_cfg[field].format(**sample_inputs)
            assert "{" not in rendered, f"Unresolved placeholder in task {task_name}.{field}"


def test_slugify() -> None:
    assert slugify("Digital Marketing Agencies!") == "digital_marketing_agencies"
    assert slugify("   ") == "market_analysis"


def test_optional_openai_provider_and_api_key_cli() -> None:
    app_cfg, _inputs, _ = prepare_runtime(
        [
            "--market",
            "SaaS",
            "--provider",
            "openai",
            "--model",
            "openai/gpt-4o",
            "--openai-api-key",
            "sk-test-optional-key",
        ]
    )
    assert app_cfg.llm.provider == "openai"
    assert app_cfg.llm.api_key == "sk-test-optional-key"
    spec = resolve_model_spec(app_cfg.llm)
    assert spec["model"] == "openai/gpt-4o"
    assert spec["source"] == "provider:openai"
