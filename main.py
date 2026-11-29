#!/usr/bin/env python
"""Root entrypoint allowing `python main.py --market ...` directly from repo root."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Disable remote telemetry & cost-map lookups by default for faster, private local runs
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

SRC_DIR = Path(__file__).resolve().parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from enterprise_market_intelligence_system___multi_expert_ai.main import cli


if __name__ == "__main__":
    try:
        sys.exit(cli())
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
