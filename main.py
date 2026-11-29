#!/usr/bin/env python
"""Root entrypoint for both Vercel ASGI (`app`) and local CLI (`python main.py ...`)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Disable remote telemetry & cost-map lookups by default for faster, private runs
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

if os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
    os.environ.setdefault("CREWAI_STORAGE_DIR", "/tmp/crewai_storage")

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from enterprise_market_intelligence_system___multi_expert_ai.main import cli
from enterprise_market_intelligence_system___multi_expert_ai.web_app import (
    create_web_app,
)

# Top-level ASGI application exported for Vercel Python runtime & uvicorn (`main:app`)
app = create_web_app()


if __name__ == "__main__":
    try:
        sys.exit(cli())
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
