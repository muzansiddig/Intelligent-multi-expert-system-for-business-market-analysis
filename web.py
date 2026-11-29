#!/usr/bin/env python
"""Launch the simple Arabic/English Web UI (foreground or background)."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

ROOT_DIR = Path(__file__).resolve().parent
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Launch the simple Web UI for the AI Business Strategy System."
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port number (default: 8000)")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the browser tab.",
    )
    parser.add_argument(
        "--background",
        action="store_true",
        help="Start the web server in the background so your terminal stays free for code/commands.",
    )
    args = parser.parse_args()

    if args.background:
        cmd = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--host",
            args.host,
            "--port",
            str(args.port),
            "--no-browser",
        ]
        creationflags = 0
        if os.name == "nt":
            creationflags = (
                subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            )
        proc = subprocess.Popen(
            cmd,
            cwd=str(ROOT_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        url = f"http://{args.host}:{args.port}"
        print(f"Web UI started in background (PID: {proc.pid}) -> {url}")
        print("Your terminal is free — you can keep writing normal commands or code.")
        if not args.no_browser:
            time.sleep(1.0)
            webbrowser.open(url)
        return 0

    from enterprise_market_intelligence_system___multi_expert_ai.web_app import (
        serve_web_app,
    )

    serve_web_app(host=args.host, port=args.port, open_browser=not args.no_browser)
    return 0


if __name__ == "__main__":
    sys.exit(main())
