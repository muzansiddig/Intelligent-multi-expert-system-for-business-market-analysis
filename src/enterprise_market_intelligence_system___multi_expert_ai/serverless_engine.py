"""Lightweight, zero-bloat OpenAI-compatible LLM & 6-Expert Engine for Vercel Serverless.

Used automatically on Vercel (or when optional CrewAI extras are not installed) so the
deployment bundle stays ~30 MB (well under Vercel's 500 MB limit) while still running
all 6 experts from agents.yaml/tasks.yaml with real-time streaming, free web search,
deterministic financial modeling, and 5-pillar QA validation.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests
import yaml

from .config_loader import (
    AppConfig,
    detect_output_language,
    resolve_model_spec,
)
from .quality_assurance import (
    REPORT_FILES,
    build_task_guardrail,
    write_executive_summary_and_qa,
)
from .tools.financial_calculator_tool import (
    FinancialModelInput,
    compute_financial_model,
    format_financial_model_markdown,
)
from .tools.web_search_tool import FreeWebSearchTool


class LLMAPIError(RuntimeError):
    """Structured upstream LLM error carrying an accurate HTTP status code."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def _resolve_openai_compatible_endpoint(
    app_config: AppConfig,
) -> tuple[str, str, str]:
    """Return (endpoint_url, api_key, bare_model_name) for OpenAI/Groq/Ollama."""
    spec = resolve_model_spec(app_config.llm)
    full_model = spec["model"]

    if full_model.startswith("ollama/"):
        bare = full_model.split("/", 1)[1]
        base = app_config.llm.base_url.rstrip("/")
        if not base.endswith("/v1"):
            base = f"{base}/v1"
        return f"{base}/chat/completions", "ollama", bare

    if full_model.startswith("groq/"):
        bare = full_model.split("/", 1)[1]
        api_key = app_config.llm.api_key or os.getenv("GROQ_API_KEY", "")
        if not api_key:
            raise RuntimeError("GROQ_API_KEY is missing.")
        return "https://api.groq.com/openai/v1/chat/completions", api_key, bare

    if full_model.startswith("gemini/"):
        bare = full_model.split("/", 1)[1]
        api_key = (
            app_config.llm.api_key
            or os.getenv("GEMINI_API_KEY")
            or os.getenv("GOOGLE_API_KEY", "")
        )
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is missing.")
        return (
            "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            api_key,
            bare,
        )

    # Default: OpenAI
    bare = full_model.split("/", 1)[1] if "/" in full_model else full_model
    api_key = app_config.llm.api_key or os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is missing. Enter your OpenAI API key in Settings (⚙️) "
            "or set OPENAI_API_KEY in Vercel Environment Variables."
        )
    return "https://api.openai.com/v1/chat/completions", api_key, bare


def call_lightweight_chat_llm(
    app_config: AppConfig,
    messages: List[Dict[str, str]],
    *,
    stream: bool = False,
    on_delta: Optional[Callable[[str], None]] = None,
) -> str:
    """Call OpenAI/Groq/Gemini/Ollama Chat Completions directly over HTTPS."""
    url, api_key, model_name = _resolve_openai_compatible_endpoint(app_config)
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "temperature": app_config.llm.temperature,
        "stream": stream,
    }
    if app_config.llm.max_tokens is not None:
        payload["max_tokens"] = app_config.llm.max_tokens

    timeout = min(max(app_config.llm.timeout, 15), 180)
    try:
        resp = requests.post(
            url, headers=headers, json=payload, timeout=timeout, stream=stream
        )
    except requests.Timeout as exc:
        raise LLMAPIError(
            "انتهت مهلة الاتصال بمزود الذكاء الاصطناعي، حاول مرة أخرى. (LLM request timed out)",
            status_code=504,
        ) from exc
    except requests.RequestException as exc:
        raise LLMAPIError(
            f"تعذر الاتصال بمزود الذكاء الاصطناعي: {exc}",
            status_code=502,
        ) from exc

    if resp.status_code >= 400:
        try:
            err_body = resp.json()
            err_msg = err_body.get("error", {}).get("message") or resp.text[:400]
        except Exception:
            err_msg = resp.text[:400]
        if resp.status_code == 401:
            raise LLMAPIError(
                "مفتاح API غير صالح أو منتهي الصلاحية — تحقق من المفتاح وأعد المحاولة. "
                f"(Invalid API key: {err_msg})",
                status_code=401,
            )
        if resp.status_code == 429:
            raise LLMAPIError(
                f"تم تجاوز حد الاستخدام أو الرصيد لدى مزود الذكاء الاصطناعي. (Rate limit/quota: {err_msg})",
                status_code=429,
            )
        mapped_status = resp.status_code if 400 <= resp.status_code < 500 else 502
        raise LLMAPIError(
            f"LLM API error ({resp.status_code}): {err_msg}",
            status_code=mapped_status,
        )

    if not stream:
        data = resp.json()
        return str(data["choices"][0]["message"]["content"] or "").strip()

    chunks: List[str] = []
    for raw_line in resp.iter_lines(decode_unicode=True):
        if not raw_line:
            continue
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if data_str == "[DONE]":
            break
        try:
            evt = json.loads(data_str)
            delta = (
                evt.get("choices", [{}])[0]
                .get("delta", {})
                .get("content")
            )
            if delta:
                chunks.append(delta)
                if on_delta:
                    on_delta(delta)
        except Exception:
            continue
    return "".join(chunks).strip()


def run_lightweight_six_expert_analysis(
    app_config: AppConfig,
    inputs: Dict[str, str],
    run_dir: Path,
    *,
    on_chunk: Optional[Callable[[str, str], None]] = None,
) -> Dict[str, Any]:
    """Run all 6 specialized experts from agents.yaml/tasks.yaml without heavy CrewAI deps."""
    pkg_dir = Path(__file__).resolve().parent
    agents_cfg = yaml.safe_load(
        (pkg_dir / "config" / "agents.yaml").read_text(encoding="utf-8")
    )
    tasks_cfg = yaml.safe_load(
        (pkg_dir / "config" / "tasks.yaml").read_text(encoding="utf-8")
    )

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

    # Pre-fetch live public market intelligence (free DuckDuckGo, zero API keys)
    web_context = ""
    if app_config.tools.web_search_enabled:
        search_tool = FreeWebSearchTool(
            default_max_results=app_config.tools.max_search_results,
            timeout_seconds=8,
        )
        web_context = search_tool._run(
            f"{inputs['target_market']} market size growth competitors {inputs['region']} {inputs['timeframe']}"
        )

    # Pre-compute deterministic multi-scenario financial baseline
    verified_finance_md = format_financial_model_markdown(
        compute_financial_model(
            FinancialModelInput(
                initial_investment=150_000,
                starting_customers=10,
                monthly_new_customers_base=8,
                monthly_arpu=1500,
                monthly_churn_rate=0.03,
                cac=3200,
                gross_margin=0.78,
                monthly_fixed_opex=22_000,
                annual_growth_acceleration=0.30,
                projection_years=5,
            )
        )
    ).split("### Raw Verified JSON")[0].strip()

    model_spec = resolve_model_spec(app_config.llm)
    outputs_by_task: Dict[str, str] = {}
    started = time.perf_counter()

    for task_name, task_def in tasks_cfg.items():
        agent_key = task_def["agent"]
        agent_def = agents_cfg[agent_key]

        role = agent_def["role"].format(**inputs).strip()
        goal = agent_def["goal"].format(**inputs).strip()
        backstory = agent_def["backstory"].format(**inputs).strip()
        description = task_def["description"].format(**inputs).strip()
        expected = task_def["expected_output"].format(**inputs).strip()

        upstream_blocks: List[str] = []
        for ctx_name in task_def.get("context", []):
            if ctx_name in outputs_by_task:
                upstream_blocks.append(
                    f"### Upstream Report ({ctx_name}):\n{outputs_by_task[ctx_name][:2200]}"
                )

        if task_name == "strategic_market_intelligence" and web_context:
            upstream_blocks.append(f"### Live Public Web Search Data:\n{web_context[:2500]}")
        if task_name == "financial_modeling_revenue_optimization":
            upstream_blocks.append(
                "### Verified Deterministic Financial Calculator Output (use these exact numbers):\n"
                + verified_finance_md
            )

        system_prompt = (
            f"You are {role}.\nGoal: {goal}\nBackstory: {backstory}\n"
            "Rules: Write executive-grade Markdown tables and plain business prose. "
            "NEVER include Python/SQL/JSON code blocks, NEVER invent URLs, and NEVER truncate lists with '...'."
        )
        user_prompt = (
            f"Task:\n{description}\n\nExpected Output:\n{expected}\n\n"
            + ("\n\n".join(upstream_blocks) if upstream_blocks else "")
        )

        if on_chunk:
            on_chunk(task_name, "")

        def _delta_cb(delta: str, _t: str = task_name) -> None:
            if on_chunk:
                on_chunk(_t, delta)

        text = call_lightweight_chat_llm(
            app_config,
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            stream=app_config.execution.stream,
            on_delta=_delta_cb,
        )

        # Apply QA guardrail with 1 automatic retry if QA enabled
        if app_config.quality_assurance.enabled:
            guard = build_task_guardrail(task_name, app_config.quality_assurance)
            ok, feedback = guard(text)
            if not ok and app_config.quality_assurance.max_retries > 0:
                text = call_lightweight_chat_llm(
                    app_config,
                    [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                        {"role": "assistant", "content": text},
                        {
                            "role": "user",
                            "content": (
                                f"Revise your report to fix these QA issues: {feedback}. "
                                "Return the complete improved Markdown report."
                            ),
                        },
                    ],
                    stream=False,
                )

        outputs_by_task[task_name] = text
        if task_name in REPORT_FILES:
            filename = REPORT_FILES[task_name][0]
            (run_dir / filename).write_text(text + "\n", encoding="utf-8")

    elapsed = time.perf_counter() - started
    summary_path, qa_path, audit = write_executive_summary_and_qa(
        output_dir=run_dir,
        inputs=inputs,
        model_used=model_spec["model"],
        elapsed_seconds=elapsed,
        outputs_by_task=outputs_by_task,
        qa_config=app_config.quality_assurance,
    )
    return {
        "output_dir": str(run_dir.resolve()),
        "summary_path": str(summary_path.resolve()),
        "qa_path": str(qa_path.resolve()),
        "audit": audit,
        "result": outputs_by_task,
    }
