"""Configuration loader and LLM resolver for the AI Business Strategy System."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
import yaml

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional fallback
    def load_dotenv(*_args: Any, **_kwargs: Any) -> bool:
        return False


DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "llama3.2"


def is_serverless_env() -> bool:
    """Detect cloud serverless environments (e.g., Vercel, AWS Lambda) with read-only root FS."""
    return bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))

PREFERRED_OLLAMA_PREFIXES = (
    "llama3.3",
    "llama3.2",
    "llama3.1",
    "llama3",
    "qwen2.5",
    "qwen3",
    "mistral",
    "gemma3",
    "gemma2",
    "deepseek-r1",
    "phi4",
    "phi3",
)

EMBEDDING_MODEL_MARKERS = (
    "embed",
    "bge-",
    "mxbai",
    "snowflake-arctic",
    "all-minilm",
)


@dataclass
class AnalysisDefaults:
    market: str = "Digital Marketing Agencies"
    region: str = "North America"
    timeframe: str = "2025-2026"
    focus: str = "B2B Enterprise"
    language: str = "auto"


def detect_output_language(requested: str, *texts: str) -> str:
    """Resolve output language from explicit setting or user input script."""
    normalized = (requested or "auto").strip().lower()
    if normalized in {"ar", "arabic", "العربية", "عربي"}:
        return "Arabic (use clear, simple, natural Modern Standard Arabic)"
    if normalized in {"en", "english", "الانجليزية", "إنجليزي"}:
        return "English (use clear, simple, accessible business English)"
    if normalized != "auto":
        return requested.strip()

    combined = " ".join(t for t in texts if t)
    if re.search(r"[\u0600-\u06FF]", combined):
        return "Arabic (use clear, simple, natural Modern Standard Arabic)"
    return "English (use clear, simple, accessible business English)"


@dataclass
class LLMConfig:
    provider: str = "auto"  # auto | ollama | openai
    model: str = "auto"
    base_url: str = DEFAULT_OLLAMA_BASE_URL
    temperature: float = 0.3
    max_tokens: Optional[int] = 2048
    timeout: int = 300
    api_key: Optional[str] = None


DEFAULT_OPENAI_MODEL = "openai/gpt-4o-mini"
OPENAI_MODELS = (
    "openai/gpt-4o-mini",
    "openai/gpt-4o",
    "openai/gpt-4.1-mini",
    "openai/gpt-4.1",
)


@dataclass
class ExecutionConfig:
    verbose: bool = True
    stream: bool = True
    max_iter: int = 12
    max_rpm: Optional[int] = None
    max_execution_time: Optional[int] = None
    reasoning: bool = False
    output_dir: str = "outputs"


@dataclass
class ToolsConfig:
    web_search_enabled: bool = True
    web_scrape_enabled: bool = True
    financial_calculator_enabled: bool = True
    max_search_results: int = 6
    scrape_timeout_seconds: int = 15
    max_scrape_chars: int = 8000


@dataclass
class QualityAssuranceConfig:
    enabled: bool = True
    max_retries: int = 2
    min_word_count: int = 120
    require_sources: bool = True
    require_financial_metrics: bool = True
    require_timeline: bool = True


@dataclass
class AppConfig:
    defaults: AnalysisDefaults = field(default_factory=AnalysisDefaults)
    llm: LLMConfig = field(default_factory=LLMConfig)
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    tools: ToolsConfig = field(default_factory=ToolsConfig)
    quality_assurance: QualityAssuranceConfig = field(
        default_factory=QualityAssuranceConfig
    )


def find_project_root(start: Optional[Path] = None) -> Path:
    """Locate project root containing pyproject.toml or config.yaml."""
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").exists() or (candidate / "config.yaml").exists():
            return candidate
    return current


def load_app_config(config_path: Optional[str | Path] = None) -> AppConfig:
    """Load application configuration from config.yaml with safe defaults."""
    project_root = find_project_root()
    env_file = project_root / ".env"
    if env_file.exists():
        load_dotenv(env_file)

    path = Path(config_path) if config_path else (project_root / "config.yaml")
    raw: Dict[str, Any] = {}
    if path.exists():
        with path.open("r", encoding="utf-8") as fh:
            loaded = yaml.safe_load(fh)
            if isinstance(loaded, dict):
                raw = loaded

    defaults_data = raw.get("defaults") or {}
    llm_data = raw.get("llm") or {}
    exec_data = raw.get("execution") or {}
    tools_data = raw.get("tools") or {}
    qa_data = raw.get("quality_assurance") or {}

    return AppConfig(
        defaults=AnalysisDefaults(
            market=str(defaults_data.get("market", AnalysisDefaults.market)),
            region=str(defaults_data.get("region", AnalysisDefaults.region)),
            timeframe=str(defaults_data.get("timeframe", AnalysisDefaults.timeframe)),
            focus=str(defaults_data.get("focus", AnalysisDefaults.focus)),
            language=str(defaults_data.get("language", AnalysisDefaults.language)),
        ),
        llm=LLMConfig(
            provider=str(llm_data.get("provider", LLMConfig.provider)),
            model=str(llm_data.get("model", LLMConfig.model)),
            base_url=str(
                os.getenv("OLLAMA_BASE_URL")
                or llm_data.get("base_url", DEFAULT_OLLAMA_BASE_URL)
            ),
            temperature=float(llm_data.get("temperature", LLMConfig.temperature)),
            max_tokens=(
                int(llm_data["max_tokens"])
                if llm_data.get("max_tokens") is not None
                else (
                    None
                    if "max_tokens" in llm_data
                    else LLMConfig.max_tokens
                )
            ),
            timeout=int(llm_data.get("timeout", LLMConfig.timeout)),
            api_key=(
                str(llm_data["api_key"]).strip()
                if llm_data.get("api_key")
                else None
            ),
        ),
        execution=ExecutionConfig(
            verbose=bool(exec_data.get("verbose", ExecutionConfig.verbose)),
            stream=bool(exec_data.get("stream", ExecutionConfig.stream)),
            max_iter=int(exec_data.get("max_iter", ExecutionConfig.max_iter)),
            max_rpm=(
                int(exec_data["max_rpm"])
                if exec_data.get("max_rpm") is not None
                else None
            ),
            max_execution_time=(
                int(exec_data["max_execution_time"])
                if exec_data.get("max_execution_time") is not None
                else None
            ),
            reasoning=bool(exec_data.get("reasoning", ExecutionConfig.reasoning)),
            output_dir=str(exec_data.get("output_dir", ExecutionConfig.output_dir)),
        ),
        tools=ToolsConfig(
            web_search_enabled=bool(
                tools_data.get("web_search_enabled", ToolsConfig.web_search_enabled)
            ),
            web_scrape_enabled=bool(
                tools_data.get("web_scrape_enabled", ToolsConfig.web_scrape_enabled)
            ),
            financial_calculator_enabled=bool(
                tools_data.get(
                    "financial_calculator_enabled",
                    ToolsConfig.financial_calculator_enabled,
                )
            ),
            max_search_results=int(
                tools_data.get("max_search_results", ToolsConfig.max_search_results)
            ),
            scrape_timeout_seconds=int(
                tools_data.get(
                    "scrape_timeout_seconds", ToolsConfig.scrape_timeout_seconds
                )
            ),
            max_scrape_chars=int(
                tools_data.get("max_scrape_chars", ToolsConfig.max_scrape_chars)
            ),
        ),
        quality_assurance=QualityAssuranceConfig(
            enabled=bool(qa_data.get("enabled", QualityAssuranceConfig.enabled)),
            max_retries=int(
                qa_data.get("max_retries", QualityAssuranceConfig.max_retries)
            ),
            min_word_count=int(
                qa_data.get("min_word_count", QualityAssuranceConfig.min_word_count)
            ),
            require_sources=bool(
                qa_data.get("require_sources", QualityAssuranceConfig.require_sources)
            ),
            require_financial_metrics=bool(
                qa_data.get(
                    "require_financial_metrics",
                    QualityAssuranceConfig.require_financial_metrics,
                )
            ),
            require_timeline=bool(
                qa_data.get("require_timeline", QualityAssuranceConfig.require_timeline)
            ),
        ),
    )


def list_ollama_models(base_url: str = DEFAULT_OLLAMA_BASE_URL, timeout: float = 2.0) -> List[str]:
    """Return locally installed Ollama chat model names if Ollama server is running."""
    try:
        response = requests.get(f"{base_url.rstrip('/')}/api/tags", timeout=timeout)
        response.raise_for_status()
        payload = response.json()
        models = [
            item["name"]
            for item in payload.get("models", [])
            if isinstance(item, dict) and item.get("name")
        ]
        return [
            name
            for name in models
            if not any(marker in name.lower() for marker in EMBEDDING_MODEL_MARKERS)
        ]
    except Exception:
        return []


def pick_best_ollama_model(installed: List[str]) -> Optional[str]:
    """Choose the best chat model from locally installed Ollama models."""
    if not installed:
        return None
    for prefix in PREFERRED_OLLAMA_PREFIXES:
        for name in installed:
            if name.lower().startswith(prefix):
                return name
    return installed[0]


def resolve_model_spec(llm_config: LLMConfig) -> Dict[str, Any]:
    """
    Resolve the LLM model and optional base_url.

    Priority when model == 'auto':
      1. MODEL environment variable
      2. Free local Ollama server (auto-detects installed model)
      3. Free-tier / configured cloud API keys (GROQ, GEMINI, OPENAI, ANTHROPIC)
      4. Fallback to local ollama/llama3.2
    """
    requested = (llm_config.model or "auto").strip()
    provider = (llm_config.provider or "auto").strip().lower()
    env_model = os.getenv("MODEL", "").strip()

    if provider == "openai":
        model_name = (
            requested
            if requested.lower() != "auto"
            else (os.getenv("OPENAI_MODEL_NAME") or DEFAULT_OPENAI_MODEL)
        )
        if "/" not in model_name:
            model_name = f"openai/{model_name}"
        spec: Dict[str, Any] = {
            "model": model_name,
            "temperature": llm_config.temperature,
            "source": "provider:openai",
        }
        if llm_config.max_tokens is not None:
            spec["max_tokens"] = llm_config.max_tokens
        return spec

    if provider == "ollama" and requested.lower() == "auto":
        installed_ollama = list_ollama_models(llm_config.base_url)
        best_ollama = pick_best_ollama_model(installed_ollama) or DEFAULT_OLLAMA_MODEL
        spec = {
            "model": f"ollama/{best_ollama}",
            "base_url": llm_config.base_url,
            "temperature": llm_config.temperature,
            "source": "provider:ollama",
        }
        if llm_config.max_tokens is not None:
            spec["max_tokens"] = llm_config.max_tokens
        return spec

    if requested.lower() != "auto":
        spec = {
            "model": requested,
            "temperature": llm_config.temperature,
            "source": "config/cli",
        }
        if requested.startswith("ollama/"):
            spec["base_url"] = llm_config.base_url
        if llm_config.max_tokens is not None:
            spec["max_tokens"] = llm_config.max_tokens
        return spec

    if llm_config.api_key:
        model_name = os.getenv("OPENAI_MODEL_NAME", DEFAULT_OPENAI_MODEL)
        if "/" not in model_name:
            model_name = f"openai/{model_name}"
        spec = {
            "model": model_name,
            "temperature": llm_config.temperature,
            "source": "openai:api-key",
        }
        if llm_config.max_tokens is not None:
            spec["max_tokens"] = llm_config.max_tokens
        return spec

    if env_model:
        spec = {
            "model": env_model,
            "temperature": llm_config.temperature,
            "source": "env:MODEL",
        }
        if env_model.startswith("ollama/"):
            spec["base_url"] = llm_config.base_url
        if llm_config.max_tokens is not None:
            spec["max_tokens"] = llm_config.max_tokens
        return spec

    installed_ollama = [] if is_serverless_env() else list_ollama_models(llm_config.base_url)
    best_ollama = pick_best_ollama_model(installed_ollama)
    if best_ollama:
        spec = {
            "model": f"ollama/{best_ollama}",
            "base_url": llm_config.base_url,
            "temperature": llm_config.temperature,
            "source": "ollama:auto-detected",
        }
        if llm_config.max_tokens is not None:
            spec["max_tokens"] = llm_config.max_tokens
        return spec

    if os.getenv("GROQ_API_KEY"):
        model_name = "groq/llama-3.3-70b-versatile"
        source = "env:GROQ_API_KEY"
    elif os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
        model_name = "gemini/gemini-2.0-flash"
        source = "env:GEMINI_API_KEY"
    elif os.getenv("OPENAI_API_KEY"):
        model_name = os.getenv("OPENAI_MODEL_NAME", DEFAULT_OPENAI_MODEL)
        if "/" not in model_name:
            model_name = f"openai/{model_name}"
        source = "env:OPENAI_API_KEY"
    elif os.getenv("ANTHROPIC_API_KEY"):
        model_name = "anthropic/claude-sonnet-4-20250514"
        source = "env:ANTHROPIC_API_KEY"
    elif is_serverless_env():
        model_name = DEFAULT_OPENAI_MODEL
        source = "serverless:openai"
    else:
        model_name = f"ollama/{DEFAULT_OLLAMA_MODEL}"
        source = "default:ollama"

    spec = {
        "model": model_name,
        "temperature": llm_config.temperature,
        "source": source,
    }
    if model_name.startswith("ollama/"):
        spec["base_url"] = llm_config.base_url
    if llm_config.max_tokens is not None:
        spec["max_tokens"] = llm_config.max_tokens
    return spec


def build_crewai_llm(llm_config: LLMConfig) -> Any:
    """Create a crewai.LLM instance from the resolved model specification."""
    from crewai import LLM

    spec = resolve_model_spec(llm_config)
    kwargs: Dict[str, Any] = {
        "model": spec["model"],
        "temperature": spec["temperature"],
        "timeout": llm_config.timeout,
    }
    if "base_url" in spec:
        kwargs["base_url"] = spec["base_url"]
    if "max_tokens" in spec:
        kwargs["max_tokens"] = spec["max_tokens"]
    if llm_config.api_key:
        kwargs["api_key"] = llm_config.api_key
    elif spec["model"].startswith("openai/") and os.getenv("OPENAI_API_KEY"):
        kwargs["api_key"] = os.getenv("OPENAI_API_KEY")
    return LLM(**kwargs)


def slugify(text: str) -> str:
    """Convert arbitrary text into a safe directory/filename slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return cleaned[:60] or "market_analysis"


def check_environment(app_config: AppConfig) -> Dict[str, Any]:
    """Inspect runtime readiness: CrewAI, Ollama/LLM provider, and configuration."""
    crewai_version: Optional[str] = None
    try:
        import crewai

        crewai_version = getattr(crewai, "__version__", "installed")
    except ImportError:
        crewai_version = None

    installed_ollama = list_ollama_models(app_config.llm.base_url)
    spec = resolve_model_spec(app_config.llm)
    model = spec["model"]

    llm_ready = False
    llm_note = ""
    if model.startswith("ollama/"):
        target = model.split("/", 1)[1]
        if installed_ollama:
            matched = any(
                m == target or m.startswith(f"{target}:") for m in installed_ollama
            )
            if matched:
                llm_ready = True
                llm_note = f"Free local Ollama ready with model '{target}'."
            else:
                llm_ready = False
                llm_note = (
                    f"Ollama is running, but model '{target}' is not pulled yet. "
                    f"Installed: {', '.join(installed_ollama)}. "
                    f"Run: ollama pull {target}"
                )
        else:
            llm_ready = False
            llm_note = (
                f"Ollama server not reachable at {app_config.llm.base_url}. "
                f"Start Ollama and pull a free model: ollama pull {DEFAULT_OLLAMA_MODEL}"
            )
    elif model.startswith("openai/"):
        has_openai_key = bool(app_config.llm.api_key or os.getenv("OPENAI_API_KEY"))
        if has_openai_key:
            llm_ready = True
            llm_note = f"OpenAI model '{model}' ready."
        else:
            llm_ready = False
            llm_note = (
                f"OpenAI model '{model}' selected, but OPENAI_API_KEY is missing. "
                "Set OPENAI_API_KEY in .env, pass --openai-api-key, or enter it in the Web UI."
            )
    else:
        llm_ready = True
        llm_note = f"Configured cloud provider model '{model}' via {spec['source']}."

    return {
        "serverless": is_serverless_env(),
        "crewai_installed": crewai_version is not None,
        "crewai_version": crewai_version,
        "resolved_model": model,
        "model_source": spec["source"],
        "ollama_base_url": app_config.llm.base_url,
        "ollama_models": installed_ollama,
        "openai_models": list(OPENAI_MODELS),
        "openai_configured": bool(app_config.llm.api_key or os.getenv("OPENAI_API_KEY")),
        "llm_ready": llm_ready,
        "llm_note": llm_note,
        "free_tools_ready": True,
    }


def save_env_key(project_root: Path, key_name: str, value: str) -> Path:
    """Safely create or update a key inside the local gitignored .env file (local only)."""
    clean_val = value.strip().replace("\r", "").replace("\n", "")
    env_path = project_root / ".env"
    if is_serverless_env():
        # Never mutate shared process env across multi-user serverless visitors
        return env_path

    os.environ[key_name] = clean_val

    lines: List[str] = []
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()

    prefix = f"{key_name}="
    updated = False
    new_lines: List[str] = []
    for line in lines:
        if line.strip().startswith(prefix):
            new_lines.append(f"{prefix}{clean_val}")
            updated = True
        else:
            new_lines.append(line)
    if not updated:
        new_lines.append(f"{prefix}{clean_val}")

    env_path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")
    return env_path
