"""Dedicated Business Strategy Chatbot Web App with Persistent Local Memory."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import uuid
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from urllib.parse import urlparse

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import (
    HTMLResponse,
    JSONResponse,
    StreamingResponse,
)
from starlette.routing import Route

from .config_loader import (
    AppConfig,
    build_crewai_llm,
    check_environment,
    detect_output_language,
    find_project_root,
    is_serverless_env,
    load_app_config,
    resolve_model_spec,
    save_env_key,
)
from .main import execute_analysis
from .memory_store import LocalMemoryStore
from .quality_assurance import REPORT_FILES

# Disable remote telemetry & cost-map lookups by default
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

BLOCKED_PATH_PARTS = {".git", ".venv", "__pycache__", ".pytest_cache", "node_modules"}
BLOCKED_FILENAMES = {".env"}

MAX_CONCURRENT_ANALYSES = 2
MAX_STORED_JOBS = 30
MAX_STREAM_CHARS = 80_000
MAX_MESSAGE_CHARS = 8_000

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'"
    ),
}


ALLOWED_ORIGIN_HOSTS = {"127.0.0.1", "localhost", "::1"}


def is_allowed_origin(
    origin: Optional[str], request_host: Optional[str] = None
) -> bool:
    """Allow same-origin requests (localhost or deployed host) and reject cross-site CSRF."""
    if not origin:
        return True
    parsed = urlparse(origin.strip())
    if parsed.scheme not in {"http", "https"}:
        return False
    origin_host = (parsed.hostname or "").lower()
    if origin_host in ALLOWED_ORIGIN_HOSTS:
        return True
    if request_host:
        req_hostname = request_host.split(":", 1)[0].strip().lower()
        if req_hostname and origin_host == req_hostname:
            return True
    return False


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Enforce same-origin CSRF protection and browser security headers."""

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
            origin = request.headers.get("origin")
            host = request.headers.get("host")
            if not is_allowed_origin(origin, request_host=host):
                resp = JSONResponse(
                    {"error": "Cross-origin state-changing request blocked (CSRF protection)."},
                    status_code=403,
                )
                for header, value in SECURITY_HEADERS.items():
                    resp.headers.setdefault(header, value)
                return resp

        response = await call_next(request)
        for header, value in SECURITY_HEADERS.items():
            response.headers.setdefault(header, value)
        return response
TRIVIAL_GREETINGS = {
    "hi",
    "hello",
    "hey",
    "yo",
    "test",
    "مرحبا",
    "اهلا",
    "أهلا",
    "اهلاً",
    "هلا",
    "سلام",
    "السلام عليكم",
}

TASK_ORDER = list(REPORT_FILES.keys())
TASK_LABELS = {
    "strategic_market_intelligence": {
        "ar": "1. خبير الاستراتيجية والسوق",
        "en": "1. Strategy & Market Analysis",
    },
    "growth_marketing_strategy": {
        "ar": "2. خبير التسويق والنمو",
        "en": "2. Growth Marketing Plan",
    },
    "financial_modeling_revenue_optimization": {
        "ar": "3. المحلل المالي والأرباح",
        "en": "3. Financial Model & ROI",
    },
    "advanced_sales_intelligence_execution": {
        "ar": "4. مدير المبيعات والعملاء",
        "en": "4. Sales Operations Plan",
    },
    "technical_solutions_integration_architecture": {
        "ar": "5. مهندس الحلول التقنية",
        "en": "5. Technical Implementation",
    },
    "operational_excellence_feedback_integration": {
        "ar": "6. مدير العمليات والخطة الموحدة",
        "en": "6. Operations Excellence Plan",
    },
}

FRIENDLY_REPORT_NAMES: Dict[str, Dict[str, str]] = {
    "00_executive_summary.md": {"ar": "الملخص التنفيذي الشامل", "en": "Executive Summary"},
    "01_market_analysis_report.md": {"ar": "تحليل السوق والمنافسين", "en": "Market Analysis"},
    "02_marketing_strategy_plan.md": {"ar": "خطة التسويق والنمو", "en": "Marketing Strategy"},
    "03_financial_model.md": {"ar": "النموذج المالي والأرباح", "en": "Financial Model"},
    "04_sales_operations_plan.md": {"ar": "خطة المبيعات والعملاء", "en": "Sales Operations"},
    "05_technical_implementation_guide.md": {"ar": "خطة التنفيذ التقني", "en": "Technical Guide"},
    "06_operations_excellence_plan.md": {"ar": "خطة التشغيل والأداء", "en": "Operations Plan"},
}


@dataclass
class AnalysisJob:
    job_id: str
    conversation_id: str
    inputs: Dict[str, str]
    model: str
    fast: bool
    status: str = "queued"  # queued | running | completed | failed
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    current_task: str = ""
    current_step_index: int = 0
    stream_chunks: List[str] = field(default_factory=list)
    run_id: str = ""
    output_dir: str = ""
    error: str = ""
    audit: Optional[Dict[str, Any]] = None
    elapsed_seconds: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def append_chunk(self, task_name: str, content: str) -> None:
        with self._lock:
            if task_name and task_name != self.current_task:
                self.current_task = task_name
                if task_name in TASK_ORDER:
                    self.current_step_index = TASK_ORDER.index(task_name) + 1
                label = TASK_LABELS.get(task_name, {}).get("ar", task_name)
                self.stream_chunks.append(f"\n\n### {label}\n")
            if content:
                self.stream_chunks.append(content)
            # Enforce memory bound on long-running streams
            total_len = sum(len(c) for c in self.stream_chunks)
            if total_len > MAX_STREAM_CHARS:
                joined = "".join(self.stream_chunks)[-MAX_STREAM_CHARS:]
                self.stream_chunks = [joined]

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            files = _list_run_markdown_files(Path(self.output_dir)) if self.output_dir else []
            return {
                "job_id": self.job_id,
                "conversation_id": self.conversation_id,
                "status": self.status,
                "inputs": self.inputs,
                "model": self.model,
                "fast": self.fast,
                "created_at": self.created_at,
                "current_task": self.current_task,
                "current_step_index": self.current_step_index,
                "total_steps": len(TASK_ORDER),
                "stream_text": "".join(self.stream_chunks)[-40000:],
                "run_id": self.run_id,
                "files": files,
                "error": self.error,
                "audit": self.audit,
                "elapsed_seconds": round(self.elapsed_seconds, 1),
            }


JOBS: Dict[str, AnalysisJob] = {}
JOBS_LOCK = threading.Lock()


def _prune_old_jobs_locked() -> None:
    """Keep in-memory job cache bounded for long-running server scalability."""
    if len(JOBS) <= MAX_STORED_JOBS:
        return
    completed_ids = [
        jid for jid, j in JOBS.items() if j.status in {"completed", "failed"}
    ]
    for jid in completed_ids:
        if len(JOBS) <= MAX_STORED_JOBS:
            break
        JOBS.pop(jid, None)


def _validate_analysis_prompt(text: str) -> Optional[str]:
    """Reject empty or trivial greeting prompts before launching 6 heavy agents."""
    cleaned = text.strip()
    if len(cleaned) < 3 or cleaned.lower() in TRIVIAL_GREETINGS:
        return (
            "اكتب وصفاً أوضح لفكرة المشروع أو السوق (مثلاً: متجر عطور إلكتروني في السعودية)، "
            "أو استخدم زر المحادثة السريعة للترحيب والأسئلة القصيرة."
        )
    return None


def _safe_resolve_under(base: Path, rel_path: str) -> Path:
    """Ensure a user-supplied relative path stays strictly inside base directory."""
    if not rel_path or rel_path.startswith(("/", "\\")):
        raise ValueError("Invalid relative file path.")
    candidate = (base / rel_path).resolve()
    base_resolved = base.resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError as exc:
        raise ValueError("Access outside allowed directory is not allowed.") from exc

    rel_parts = candidate.relative_to(base_resolved).parts
    if any(part in BLOCKED_PATH_PARTS for part in rel_parts):
        raise ValueError("Access to protected directory is not allowed.")
    if candidate.name in BLOCKED_FILENAMES:
        raise ValueError("Access to protected file is not allowed.")
    return candidate


def _list_run_markdown_files(folder: Path) -> List[Dict[str, str]]:
    if not folder.exists() or not folder.is_dir():
        return []
    items: List[Dict[str, str]] = []
    for p in sorted(folder.iterdir()):
        if p.is_file() and p.suffix.lower() == ".md":
            labels = FRIENDLY_REPORT_NAMES.get(
                p.name, {"ar": p.stem.replace("_", " "), "en": p.stem.replace("_", " ")}
            )
            items.append({"name": p.name, "ar": labels["ar"], "en": labels["en"]})
    return items


def parse_simple_user_request(
    payload: Dict[str, Any], app_config: AppConfig
) -> Dict[str, str]:
    """Convert plain everyday user language into structured Crew inputs."""
    prompt = str(payload.get("prompt") or payload.get("message") or "").strip()
    market = str(payload.get("market") or "").strip()
    region = str(payload.get("region") or "").strip()
    timeframe = str(payload.get("timeframe") or "").strip()
    focus = str(payload.get("focus") or "").strip()
    language = str(payload.get("language") or app_config.defaults.language).strip()

    if not market and prompt:
        market = prompt

    target_market = market or app_config.defaults.market
    resolved_region = region or app_config.defaults.region
    resolved_timeframe = timeframe or app_config.defaults.timeframe
    resolved_focus = focus or app_config.defaults.focus
    output_language = detect_output_language(
        language, prompt, target_market, resolved_region, resolved_focus
    )

    return {
        "target_market": target_market,
        "region": resolved_region,
        "timeframe": resolved_timeframe,
        "focus": resolved_focus,
        "output_language": output_language,
    }


def _apply_llm_overrides(
    cfg: AppConfig, payload: Dict[str, Any], root: Path
) -> str:
    """Apply optional provider/model/OpenAI API key settings from request payload."""
    requested_provider = str(payload.get("provider") or "").strip().lower()
    if requested_provider in {"auto", "ollama", "openai"}:
        cfg.llm.provider = requested_provider

    requested_model = str(payload.get("model") or "").strip()
    if requested_model:
        cfg.llm.model = requested_model

    openai_api_key = str(payload.get("openai_api_key") or "").strip()
    if openai_api_key:
        cfg.llm.api_key = openai_api_key
        if cfg.llm.provider == "auto" and cfg.llm.model.lower() == "auto":
            cfg.llm.provider = "openai"
        if bool(payload.get("save_openai_key", False)):
            save_env_key(root, "OPENAI_API_KEY", openai_api_key)

    return resolve_model_spec(cfg.llm)["model"]


def call_chat_llm(
    cfg: AppConfig,
    messages: List[Dict[str, str]],
) -> str:
    """Send a memory-aware conversational request to the active LLM (Ollama/OpenAI/Groq/Gemini)."""
    from .serverless_engine import LLMAPIError, call_lightweight_chat_llm

    resolved = resolve_model_spec(cfg.llm)["model"]
    if resolved.startswith("anthropic/"):
        llm = build_crewai_llm(cfg.llm)
        response = llm.call(messages)
        return str(response or "").strip()

    try:
        return call_lightweight_chat_llm(cfg, messages, stream=False)
    except LLMAPIError:
        # Never mask real upstream API errors (401/429/timeout) with a CrewAI import error
        raise


def _run_job_worker(
    job: AnalysisJob,
    app_config: AppConfig,
    memory: LocalMemoryStore,
) -> None:
    started = time.perf_counter()
    job.status = "running"

    def _on_run_created(run_dir: Path) -> None:
        with job._lock:
            job.output_dir = str(run_dir.resolve())
            job.run_id = run_dir.name
        memory.update_conversation(job.conversation_id, run_id=run_dir.name)

    try:
        outcome = execute_analysis(
            app_config,
            job.inputs,
            on_chunk=job.append_chunk,
            on_run_created=_on_run_created,
        )
        run_path = Path(outcome["output_dir"])
        summary_file = Path(outcome["summary_path"])
        summary_text = (
            summary_file.read_text(encoding="utf-8", errors="replace")
            if summary_file.exists()
            else "".join(job.stream_chunks)
        )
        with job._lock:
            job.output_dir = str(run_path.resolve())
            job.run_id = run_path.name
            job.audit = outcome["audit"]
            job.elapsed_seconds = time.perf_counter() - started
            job.current_step_index = len(TASK_ORDER)
            job.status = "completed"

        memory.update_conversation(
            job.conversation_id,
            run_id=run_path.name,
            model=job.model,
            summary=summary_text[:1500],
        )
        memory.add_message(
            job.conversation_id,
            "assistant",
            summary_text[:4000],
            msg_type="analysis",
            run_id=run_path.name,
        )
    except Exception as exc:
        with job._lock:
            job.error = str(exc)
            job.elapsed_seconds = time.perf_counter() - started
            job.status = "failed"
        memory.add_message(
            job.conversation_id,
            "assistant",
            f"تعذر إكمال التحليل: {exc}",
            msg_type="error",
        )


def create_web_app(project_root: Optional[Path] = None) -> Starlette:
    """Create the Starlette web application for the Chatbot + Results + Local Memory."""
    root = (project_root or find_project_root()).resolve()
    html_path = Path(__file__).resolve().parent / "web" / "index.html"
    serverless = is_serverless_env()
    writable_base = Path("/tmp/ai_business_advisor") if serverless else root
    memory = LocalMemoryStore(writable_base / "data" / "memory.db")

    # Sync any previously generated outputs on this device into local memory
    initial_cfg = load_app_config(root / "config.yaml")
    if not serverless:
        memory.sync_existing_output_runs((root / initial_cfg.execution.output_dir).resolve())

    def _outputs_base() -> Path:
        cfg = load_app_config(root / "config.yaml")
        return (writable_base / cfg.execution.output_dir).resolve()

    async def index(_request: Request) -> HTMLResponse:
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    async def api_status(_request: Request) -> JSONResponse:
        cfg = load_app_config(root / "config.yaml")
        env = check_environment(cfg)
        with JOBS_LOCK:
            active_jobs = [
                j.snapshot()
                for j in JOBS.values()
                if j.status in {"queued", "running"}
            ]
        return JSONResponse(
            {
                "env": env,
                "defaults": {
                    "market": cfg.defaults.market,
                    "region": cfg.defaults.region,
                    "timeframe": cfg.defaults.timeframe,
                    "focus": cfg.defaults.focus,
                    "language": cfg.defaults.language,
                },
                "tasks": [{"id": tid, **TASK_LABELS[tid]} for tid in TASK_ORDER],
                "active_jobs": active_jobs,
            }
        )

    async def api_save_openai_key(request: Request) -> JSONResponse:
        """Save OPENAI_API_KEY locally in .env (on serverless, kept client-side per session)."""
        try:
            body = await request.json()
            api_key = str(body.get("api_key") or "").strip()
        except Exception:
            return JSONResponse({"error": "Invalid JSON body."}, status_code=400)

        if not api_key:
            return JSONResponse({"error": "OpenAI API key cannot be empty."}, status_code=400)

        if serverless:
            return JSONResponse(
                {"saved": True, "scope": "browser_session", "openai_configured": True}
            )

        save_env_key(root, "OPENAI_API_KEY", api_key)
        return JSONResponse({"saved": True, "scope": "local_env", "openai_configured": True})

    async def api_conversations(request: Request) -> JSONResponse:
        if request.method == "DELETE":
            memory.clear_all()
            return JSONResponse({"cleared": True})

        search = request.query_params.get("q", "")
        convs = memory.list_conversations(limit=60, search=search)
        out_base = _outputs_base()
        for item in convs:
            rid = item.get("run_id") or ""
            item["files"] = _list_run_markdown_files(out_base / rid) if rid else []
        return JSONResponse({"conversations": convs})

    async def api_conversation_detail(request: Request) -> JSONResponse:
        conv_id = request.path_params["conv_id"]
        if request.method == "DELETE":
            deleted = memory.delete_conversation(conv_id)
            return JSONResponse({"deleted": deleted})

        conv = memory.get_conversation(conv_id)
        if not conv:
            return JSONResponse({"error": "Conversation not found."}, status_code=404)
        out_base = _outputs_base()
        rid = conv.get("run_id") or ""
        conv["files"] = _list_run_markdown_files(out_base / rid) if rid else []
        return JSONResponse(conv)

    async def api_chat(request: Request) -> JSONResponse:
        """Memory-aware conversational chat using previous analyses & chats on this device."""
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                return JSONResponse({"error": "Invalid JSON body."}, status_code=400)
        except Exception:
            return JSONResponse({"error": "Invalid JSON body."}, status_code=400)

        user_msg = str(payload.get("message") or "").strip()
        if not user_msg:
            return JSONResponse({"error": "Message cannot be empty."}, status_code=400)
        if len(user_msg) > MAX_MESSAGE_CHARS:
            return JSONResponse(
                {"error": f"Message too long (maximum {MAX_MESSAGE_CHARS} characters)."},
                status_code=413,
            )

        cfg = load_app_config(root / "config.yaml")
        resolved_model = _apply_llm_overrides(cfg, payload, root)
        env_status = check_environment(cfg)
        if not env_status["llm_ready"]:
            return JSONResponse({"error": env_status["llm_note"]}, status_code=400)

        conv_id = str(payload.get("conversation_id") or "").strip()
        existing_conv = memory.get_conversation(conv_id) if conv_id else None
        is_new_conv = existing_conv is None

        out_lang = detect_output_language(
            str(payload.get("language") or cfg.defaults.language), user_msg
        )
        memory_context = memory.build_memory_context(
            conv_id if existing_conv else "", _outputs_base()
        )
        history = (existing_conv.get("messages", [])[-11:] if existing_conv else [])

        system_prompt = (
            "You are a dedicated, friendly AI Business Strategy & Market Intelligence Advisor. "
            f"Respond in {out_lang}. Keep explanations clear, practical, and easy to understand "
            "for a business owner — avoid showing programming code or terminal commands unless "
            "the user specifically asks for code. Use the device's saved memory of previous "
            "projects and analyses below to give continuous, personalized answers.\n\n"
            + (memory_context if memory_context else "No previous analyses saved yet.")
        )

        llm_messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for m in history:
            role = "assistant" if m["role"] == "assistant" else "user"
            llm_messages.append({"role": role, "content": m["content"][:3000]})
        llm_messages.append({"role": "user", "content": user_msg[:3000]})

        # Call LLM BEFORE writing to SQLite so failed calls NEVER create ghost conversations!
        from .serverless_engine import LLMAPIError

        try:
            reply = await asyncio.to_thread(call_chat_llm, cfg, llm_messages)
        except LLMAPIError as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status_code)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)

        if is_new_conv:
            conv = memory.create_conversation(
                title=user_msg[:70],
                market=user_msg[:100],
                model=resolved_model,
            )
            conv_id = conv["id"]

        memory.add_message(conv_id, "user", user_msg, msg_type="chat")
        memory.add_message(conv_id, "assistant", reply, msg_type="chat")
        memory.update_conversation(conv_id, model=resolved_model, summary=reply[:400])
        updated = memory.get_conversation(conv_id) or {}
        rid = updated.get("run_id") or ""
        updated["files"] = _list_run_markdown_files(_outputs_base() / rid) if rid else []

        return JSONResponse(
            {
                "conversation_id": conv_id,
                "reply": reply,
                "model": resolved_model,
                "conversation": updated,
            }
        )

    async def api_analyze(request: Request) -> JSONResponse:
        """Start the full 6-expert market analysis in the background and save to local memory."""
        try:
            payload = await request.json()
            if not isinstance(payload, dict):
                return JSONResponse({"error": "Invalid JSON body."}, status_code=400)
        except Exception:
            return JSONResponse({"error": "Invalid JSON body."}, status_code=400)

        cfg = load_app_config(root / "config.yaml")
        cfg.execution.output_dir = str(_outputs_base())
        cfg.execution.stream = True

        resolved_model = _apply_llm_overrides(cfg, payload, root)
        env_status = check_environment(cfg)
        if not env_status["llm_ready"]:
            return JSONResponse({"error": env_status["llm_note"]}, status_code=400)

        fast = bool(payload.get("fast", True))
        if fast:
            cfg.execution.max_iter = 6
            cfg.llm.max_tokens = 1200
            cfg.tools.web_scrape_enabled = False
            cfg.quality_assurance.max_retries = 1

        if "qa_enabled" in payload:
            cfg.quality_assurance.enabled = bool(payload["qa_enabled"])

        inputs = parse_simple_user_request(payload, cfg)
        raw_prompt = str(
            payload.get("prompt") or payload.get("message") or payload.get("market") or ""
        ).strip()
        if len(raw_prompt) > MAX_MESSAGE_CHARS:
            return JSONResponse(
                {"error": f"Prompt too long (maximum {MAX_MESSAGE_CHARS} characters)."},
                status_code=413,
            )
        validation_err = _validate_analysis_prompt(raw_prompt)
        if validation_err:
            return JSONResponse({"error": validation_err}, status_code=400)

        with JOBS_LOCK:
            running_count = sum(
                1 for j in JOBS.values() if j.status in {"queued", "running"}
            )
            if running_count >= MAX_CONCURRENT_ANALYSES:
                return JSONResponse(
                    {
                        "error": (
                            f"يوجد حالياً {running_count} تحليل قيد التنفيذ بالفعل. "
                            "انتظر انتهاء أحدها قبل بدء تحليل شامل جديد للحفاظ على سرعة الجهاز."
                        )
                    },
                    status_code=429,
                )

        conv_id = str(payload.get("conversation_id") or "").strip()
        if not conv_id or not memory.get_conversation(conv_id):
            conv = memory.create_conversation(
                title=inputs["target_market"][:75],
                market=inputs["target_market"],
                region=inputs["region"],
                model=resolved_model,
            )
            conv_id = conv["id"]
        else:
            memory.update_conversation(
                conv_id,
                market=inputs["target_market"],
                region=inputs["region"],
                model=resolved_model,
            )

        user_prompt_text = raw_prompt or inputs["target_market"]
        memory.add_message(conv_id, "user", user_prompt_text, msg_type="analysis_request")

        job_id = uuid.uuid4().hex[:10]
        job = AnalysisJob(
            job_id=job_id,
            conversation_id=conv_id,
            inputs=inputs,
            model=resolved_model,
            fast=fast,
        )
        with JOBS_LOCK:
            JOBS[job_id] = job
            _prune_old_jobs_locked()

        thread = threading.Thread(
            target=_run_job_worker,
            args=(job, cfg, memory),
            daemon=True,
            name=f"analysis-job-{job_id}",
        )
        thread.start()

        return JSONResponse(job.snapshot(), status_code=202)

    async def api_get_job(request: Request) -> JSONResponse:
        job_id = request.path_params["job_id"]
        with JOBS_LOCK:
            job = JOBS.get(job_id)
        if not job:
            return JSONResponse({"error": "Job not found."}, status_code=404)
        return JSONResponse(job.snapshot())

    async def api_stream_job(request: Request) -> StreamingResponse:
        job_id = request.path_params["job_id"]
        with JOBS_LOCK:
            job = JOBS.get(job_id)
        if not job:
            return StreamingResponse(
                iter([f"data: {json.dumps({'error': 'Job not found'})}\n\n"]),
                media_type="text/event-stream",
                status_code=404,
            )

        async def event_generator():
            sent_chunks = 0
            last_status = ""
            last_step = -1
            while True:
                if await request.is_disconnected():
                    break
                with job._lock:
                    new_chunks = job.stream_chunks[sent_chunks:]
                    sent_chunks = len(job.stream_chunks)
                    status = job.status
                    step = job.current_step_index
                    task = job.current_task
                    run_id = job.run_id
                    err = job.error
                    files = (
                        _list_run_markdown_files(Path(job.output_dir))
                        if job.output_dir
                        else []
                    )

                if new_chunks or status != last_status or step != last_step:
                    payload = {
                        "status": status,
                        "current_task": task,
                        "current_step_index": step,
                        "total_steps": len(TASK_ORDER),
                        "delta": "".join(new_chunks),
                        "run_id": run_id,
                        "files": files,
                        "error": err,
                    }
                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                    last_status = status
                    last_step = step

                if status in {"completed", "failed"}:
                    yield f"event: done\ndata: {json.dumps(job.snapshot(), ensure_ascii=False)}\n\n"
                    break
                await asyncio.sleep(0.4)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    async def api_run_file(request: Request) -> JSONResponse:
        run_id = request.path_params["run_id"]
        filename = request.query_params.get("name", "")
        out_base = _outputs_base()
        try:
            target = _safe_resolve_under(out_base, f"{run_id}/{filename}")
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

        if not target.exists() or not target.is_file():
            return JSONResponse({"error": "Report not found."}, status_code=404)
        labels = FRIENDLY_REPORT_NAMES.get(
            target.name, {"ar": target.stem, "en": target.stem}
        )
        return JSONResponse(
            {
                "run_id": run_id,
                "name": target.name,
                "title_ar": labels["ar"],
                "title_en": labels["en"],
                "content": target.read_text(encoding="utf-8", errors="replace"),
            }
        )

    started_at = time.monotonic()

    async def api_health(_request: Request) -> JSONResponse:
        """Non-functional observability endpoint checking DB, concurrency, and readiness."""
        cfg = load_app_config(root / "config.yaml")
        db_health = memory.health_check()
        env = check_environment(cfg)
        with JOBS_LOCK:
            active_count = sum(
                1 for j in JOBS.values() if j.status in {"queued", "running"}
            )
            cached_jobs = len(JOBS)
        return JSONResponse(
            {
                "status": "healthy" if db_health["ok"] else "degraded",
                "uptime_seconds": round(time.monotonic() - started_at, 2),
                "memory_db": db_health,
                "jobs": {
                    "active": active_count,
                    "max_concurrent": MAX_CONCURRENT_ANALYSES,
                    "cached_in_ram": cached_jobs,
                    "max_cached": MAX_STORED_JOBS,
                },
                "llm_ready": env["llm_ready"],
                "resolved_model": env["resolved_model"],
            }
        )

    routes = [
        Route("/", index, methods=["GET"]),
        Route("/api/health", api_health, methods=["GET"]),
        Route("/api/status", api_status, methods=["GET"]),
        Route("/api/settings/openai", api_save_openai_key, methods=["POST"]),
        Route("/api/conversations", api_conversations, methods=["GET", "DELETE"]),
        Route(
            "/api/conversations/{conv_id}",
            api_conversation_detail,
            methods=["GET", "DELETE"],
        ),
        Route("/api/chat", api_chat, methods=["POST"]),
        Route("/api/analyze", api_analyze, methods=["POST"]),
        Route("/api/jobs/{job_id}", api_get_job, methods=["GET"]),
        Route("/api/jobs/{job_id}/stream", api_stream_job, methods=["GET"]),
        Route("/api/runs/{run_id}/file", api_run_file, methods=["GET"]),
    ]
    return Starlette(
        debug=False,
        routes=routes,
        middleware=[Middleware(SecurityHeadersMiddleware)],
    )


def serve_web_app(
    host: str = "127.0.0.1",
    port: int = 8000,
    open_browser: bool = True,
) -> None:
    """Start the local Uvicorn server for the Dedicated Chatbot Web UI."""
    import uvicorn

    url = f"http://{host}:{port}"
    print("\n" + "=" * 64)
    print("AI Business Strategy Chatbot — Dedicated Web Interface")
    print("=" * 64)
    print(f"URL    : {url}")
    print("Memory : Local SQLite database saved automatically on this device")
    print("=" * 64 + "\n")

    if open_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    app = create_web_app()
    uvicorn.run(app, host=host, port=port, log_level="warning")
