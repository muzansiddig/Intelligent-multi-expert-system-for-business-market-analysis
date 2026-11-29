#!/usr/bin/env python
"""CLI and CrewAI entrypoints for the AI Business Strategy & Market Intelligence System."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

# Disable remote telemetry & cost-map lookups by default for faster, private local runs
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

from .config_loader import (
    AppConfig,
    check_environment,
    detect_output_language,
    load_app_config,
    resolve_model_spec,
    slugify,
)
from .quality_assurance import REPORT_FILES, write_executive_summary_and_qa

SUBCOMMANDS = {"run", "train", "replay", "test", "run_with_trigger"}


def build_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser matching all README.md usage examples."""
    parser = argparse.ArgumentParser(
        prog="main.py",
        description=(
            "AI Business Strategy & Market Intelligence System — "
            "6-agent CrewAI pipeline for end-to-end market & strategy reports."
        ),
    )
    parser.add_argument(
        "--market",
        "-m",
        type=str,
        default=None,
        help='Target business sector / market (e.g., "Digital Marketing Agencies").',
    )
    parser.add_argument(
        "--region",
        "-r",
        type=str,
        default=None,
        help='Target geographic region (e.g., "North America", "Global").',
    )
    parser.add_argument(
        "--timeframe",
        "-t",
        type=str,
        default=None,
        help='Analysis timeframe (e.g., "2025-2026").',
    )
    parser.add_argument(
        "--focus",
        "-f",
        type=str,
        default=None,
        help='Strategic focus segment (e.g., "B2B Enterprise", "SMB").',
    )
    parser.add_argument(
        "--config",
        "-c",
        type=str,
        default=None,
        help="Optional path to a custom config.yaml file.",
    )
    parser.add_argument(
        "--provider",
        type=str,
        choices=["auto", "ollama", "openai"],
        default=None,
        help='Optional LLM provider: "auto" (free local Ollama first), "ollama", or "openai".',
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help=(
            'Override LLM model (e.g., "ollama/llama3.2", '
            '"openai/gpt-4o-mini", "openai/gpt-4o").'
        ),
    )
    parser.add_argument(
        "--openai-api-key",
        dest="openai_api_key",
        type=str,
        default=None,
        help="Optional OpenAI API key (sk-...) for anyone who wants to run with OpenAI.",
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=str,
        default=None,
        help="Base directory where generated Markdown reports will be saved.",
    )
    parser.add_argument(
        "--no-qa",
        action="store_true",
        help="Disable CrewAI task guardrails during execution.",
    )
    parser.add_argument(
        "--no-stream",
        action="store_true",
        help="Disable real-time token streaming output.",
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        help="Faster local mode (fewer tool iterations & shorter token cap for local CPUs).",
    )
    parser.add_argument(
        "--lang",
        "--language",
        dest="language",
        type=str,
        default=None,
        help='Report output language ("ar"/"Arabic", "en"/"English", or "auto").',
    )
    parser.add_argument(
        "--web",
        action="store_true",
        help="Launch the simple Web UI server (Arabic/English + live Code Editor).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for the Web UI server when using --web (default: 8000).",
    )
    parser.add_argument(
        "--check-env",
        action="store_true",
        help="Check runtime readiness (CrewAI, Ollama/LLM, free tools) and exit.",
    )
    return parser


def prepare_runtime(
    argv: Optional[Sequence[str]] = None,
) -> tuple[AppConfig, Dict[str, str], argparse.Namespace]:
    """Parse CLI arguments, load config.yaml, and build CrewAI inputs dictionary."""
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else [])

    app_config = load_app_config(args.config)
    if args.provider:
        app_config.llm.provider = args.provider
    if args.model:
        app_config.llm.model = args.model
    if args.openai_api_key:
        app_config.llm.api_key = args.openai_api_key.strip()
        if not args.provider and app_config.llm.model.lower() == "auto":
            app_config.llm.provider = "openai"
    if args.output_dir:
        app_config.execution.output_dir = args.output_dir
    if args.no_qa:
        app_config.quality_assurance.enabled = False
    if args.no_stream:
        app_config.execution.stream = False
    if args.fast:
        app_config.execution.max_iter = 6
        app_config.llm.max_tokens = 1200
        app_config.tools.web_scrape_enabled = False
        app_config.quality_assurance.max_retries = 1

    target_market = args.market or app_config.defaults.market
    region = args.region or app_config.defaults.region
    timeframe = args.timeframe or app_config.defaults.timeframe
    focus = args.focus or app_config.defaults.focus
    requested_lang = args.language or app_config.defaults.language

    inputs = {
        "target_market": target_market,
        "region": region,
        "timeframe": timeframe,
        "focus": focus,
        "output_language": detect_output_language(
            requested_lang, target_market, region, focus
        ),
    }
    return app_config, inputs, args


def _create_run_output_dir(base_dir: str, market: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = Path(base_dir) / f"{slugify(market)}_{timestamp}"
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir


def _extract_outputs_by_task(result: Any) -> Dict[str, str]:
    """Map CrewAI CrewOutput.tasks_output back to the 6 canonical task names."""
    task_names = list(REPORT_FILES.keys())
    outputs_by_task: Dict[str, str] = {}
    tasks_output = getattr(result, "tasks_output", None) or []

    for idx, task_out in enumerate(tasks_output):
        raw_text = getattr(task_out, "raw", None)
        text = raw_text if isinstance(raw_text, str) else str(task_out or "")
        name = getattr(task_out, "name", None)
        if name in REPORT_FILES:
            outputs_by_task[name] = text
        elif idx < len(task_names):
            outputs_by_task[task_names[idx]] = text

    if not outputs_by_task and getattr(result, "raw", None):
        outputs_by_task[task_names[-1]] = str(result.raw)
    return outputs_by_task


def _print_env_check(app_config: AppConfig) -> int:
    status = check_environment(app_config)
    print("\n=== Environment Readiness Check ===")
    print(
        f"CrewAI Installed : {'YES (' + str(status['crewai_version']) + ')' if status['crewai_installed'] else 'NO — run: uv sync or pip install -r requirements.txt'}"
    )
    print(f"Resolved LLM     : {status['resolved_model']} ({status['model_source']})")
    print(f"LLM Status       : {'READY' if status['llm_ready'] else 'ACTION NEEDED'}")
    print(f"Details          : {status['llm_note']}")
    if status["ollama_models"]:
        print(f"Ollama Models    : {', '.join(status['ollama_models'])}")
    print("Free Search/Calc : READY (DuckDuckGo + SafeWebScraper + FinancialCalculator)")
    print("===================================\n")
    return 0 if (status["crewai_installed"] and status["llm_ready"]) else 1


def execute_analysis(
    app_config: AppConfig,
    inputs: Dict[str, str],
    on_chunk: Optional[Any] = None,
    on_run_created: Optional[Any] = None,
) -> Dict[str, Any]:
    """Run the 6-agent pipeline (CrewAI locally or lightweight streaming engine on Vercel)."""
    from .config_loader import is_serverless_env

    if "output_language" not in inputs:
        inputs = {
            **inputs,
            "output_language": detect_output_language(
                app_config.defaults.language,
                inputs.get("target_market", ""),
                inputs.get("region", ""),
                inputs.get("focus", ""),
            ),
        }

    env_status = check_environment(app_config)
    if not env_status["llm_ready"]:
        raise RuntimeError(
            f"LLM not ready: {env_status['llm_note']}\n"
            "Options:\n"
            "  1) Free local mode (no API keys): install/start Ollama and run `ollama pull llama3.2`\n"
            "  2) Cloud mode: set OPENAI_API_KEY, GROQ_API_KEY, or GEMINI_API_KEY in .env / Vercel Settings"
        )

    run_dir = _create_run_output_dir(
        app_config.execution.output_dir, inputs["target_market"]
    )
    if on_run_created:
        on_run_created(run_dir)
    model_spec = resolve_model_spec(app_config.llm)

    use_crewai = not is_serverless_env()
    if use_crewai:
        try:
            from .crew import EnterpriseMarketIntelligenceSystemMultiExpertAiCrew
        except ImportError:
            use_crewai = False

    if not use_crewai:
        from .serverless_engine import run_lightweight_six_expert_analysis

        return run_lightweight_six_expert_analysis(
            app_config=app_config,
            inputs=inputs,
            run_dir=run_dir,
            on_chunk=on_chunk,
        )

    print("\n" + "=" * 68)
    print("AI Business Strategy & Market Intelligence System")
    print("=" * 68)
    print(f"Market    : {inputs['target_market']}")
    print(f"Region    : {inputs['region']}")
    print(f"Timeframe : {inputs['timeframe']}")
    print(f"Focus     : {inputs['focus']}")
    print(f"Language  : {inputs['output_language']}")
    print(f"LLM Model : {model_spec['model']} ({model_spec['source']})")
    print(f"Streaming : {'Enabled (live output)' if app_config.execution.stream else 'Disabled'}")
    print(f"QA Mode   : {'Enabled' if app_config.quality_assurance.enabled else 'Disabled'}")
    print(f"Output Dir: {run_dir.resolve()}")
    print("=" * 68 + "\n")

    start_time = time.perf_counter()
    crew_instance = EnterpriseMarketIntelligenceSystemMultiExpertAiCrew(
        app_config=app_config,
        output_dir=run_dir,
    )
    kickoff_out = crew_instance.crew().kickoff(inputs=inputs)
    is_streaming_output = hasattr(type(kickoff_out), "__iter__") and hasattr(
        type(kickoff_out), "result"
    )
    if is_streaming_output:
        last_task = None
        for chunk in kickoff_out:
            task_name = getattr(chunk, "task_name", "")
            if task_name and task_name != last_task:
                last_task = task_name
                print(f"\n\n--- Streaming: {task_name} ---\n", flush=True)
            content = getattr(chunk, "content", "")
            if content:
                print(content, end="", flush=True)
            if on_chunk and (content or task_name):
                on_chunk(task_name, content)
        print("\n", flush=True)
        result = kickoff_out.result
    else:
        result = kickoff_out
    elapsed = time.perf_counter() - start_time

    outputs_by_task = _extract_outputs_by_task(result)
    summary_path, qa_path, audit = write_executive_summary_and_qa(
        output_dir=run_dir,
        inputs=inputs,
        model_used=model_spec["model"],
        elapsed_seconds=elapsed,
        outputs_by_task=outputs_by_task,
        qa_config=app_config.quality_assurance,
    )

    print("\n" + "=" * 68)
    print(f"Analysis complete in {elapsed:.1f}s")
    print(f"Executive Summary : {summary_path.resolve()}")
    print(f"QA Audit JSON     : {qa_path.resolve()}")
    print(f"QA Score          : {audit['passed_tasks']}/{audit['total_tasks']} reports passed")
    print("=" * 68 + "\n")

    return {
        "output_dir": str(run_dir.resolve()),
        "summary_path": str(summary_path.resolve()),
        "qa_path": str(qa_path.resolve()),
        "audit": audit,
        "result": result,
    }


def run(argv: Optional[Sequence[str]] = None) -> int:
    """Run the market intelligence crew (supports CLI flags or zero-arg crewai run)."""
    effective_argv = list(argv) if argv is not None else sys.argv[1:]
    if effective_argv and effective_argv[0] == "run":
        effective_argv = effective_argv[1:]

    app_config, inputs, args = prepare_runtime(effective_argv)
    if args.web:
        from .web_app import serve_web_app

        serve_web_app(port=args.port)
        return 0
    if args.check_env:
        return _print_env_check(app_config)

    execute_analysis(app_config, inputs)
    return 0


def train(argv: Optional[Sequence[str]] = None) -> None:
    """Train the crew for a given number of iterations."""
    from .crew import EnterpriseMarketIntelligenceSystemMultiExpertAiCrew

    args = list(argv) if argv is not None else sys.argv[1:]
    if args and args[0] == "train":
        args = args[1:]
    if len(args) < 2:
        raise ValueError("Usage: train <n_iterations> <filename>")

    n_iterations = int(args[0])
    filename = args[1]
    app_config, inputs, _ = prepare_runtime(args[2:])
    EnterpriseMarketIntelligenceSystemMultiExpertAiCrew(
        app_config=app_config
    ).crew().train(n_iterations=n_iterations, filename=filename, inputs=inputs)


def replay(argv: Optional[Sequence[str]] = None) -> None:
    """Replay the crew execution from a specific task ID."""
    from .crew import EnterpriseMarketIntelligenceSystemMultiExpertAiCrew

    args = list(argv) if argv is not None else sys.argv[1:]
    if args and args[0] == "replay":
        args = args[1:]
    if len(args) < 1:
        raise ValueError("Usage: replay <task_id>")

    task_id = args[0]
    EnterpriseMarketIntelligenceSystemMultiExpertAiCrew().crew().replay(task_id=task_id)


def test(argv: Optional[Sequence[str]] = None) -> None:
    """Test the crew execution and evaluate results."""
    from .crew import EnterpriseMarketIntelligenceSystemMultiExpertAiCrew

    args = list(argv) if argv is not None else sys.argv[1:]
    if args and args[0] == "test":
        args = args[1:]
    if len(args) < 2:
        raise ValueError("Usage: test <n_iterations> <eval_llm>")

    n_iterations = int(args[0])
    eval_llm = args[1]
    app_config, inputs, _ = prepare_runtime(args[2:])
    EnterpriseMarketIntelligenceSystemMultiExpertAiCrew(
        app_config=app_config
    ).crew().test(n_iterations=n_iterations, eval_llm=eval_llm, inputs=inputs)


def run_with_trigger(argv: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """Run the crew with a JSON trigger payload (CrewAI automation/webhook entrypoint)."""
    args = list(argv) if argv is not None else sys.argv[1:]
    if args and args[0] == "run_with_trigger":
        args = args[1:]

    payload: Dict[str, Any] = {}
    if args:
        try:
            payload = json.loads(args[0])
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON trigger payload: {exc}") from exc

    app_config = load_app_config()
    inputs = {
        "target_market": str(
            payload.get("target_market")
            or payload.get("market")
            or app_config.defaults.market
        ),
        "region": str(payload.get("region") or app_config.defaults.region),
        "timeframe": str(payload.get("timeframe") or app_config.defaults.timeframe),
        "focus": str(payload.get("focus") or app_config.defaults.focus),
    }
    return execute_analysis(app_config, inputs)


def cli(argv: Optional[Sequence[str]] = None) -> int:
    """Unified CLI dispatcher supporting both direct flags and CrewAI subcommands."""
    raw_args: List[str] = list(argv) if argv is not None else sys.argv[1:]

    if raw_args and raw_args[0] in SUBCOMMANDS:
        command = raw_args[0]
        rest = raw_args[1:]
        if command == "run":
            return run(rest)
        if command == "train":
            train(rest)
            return 0
        if command == "replay":
            replay(rest)
            return 0
        if command == "test":
            test(rest)
            return 0
        if command == "run_with_trigger":
            run_with_trigger(rest)
            return 0

    return run(raw_args)


if __name__ == "__main__":
    try:
        sys.exit(cli())
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
