# 🚀 AI Business Strategy & Market Intelligence System

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Vercel-000000?style=for-the-badge&logo=vercel)](https://intelligent-multi-expert-system-for.vercel.app/)
[![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.13-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Tests](https://img.shields.io/badge/Tests-44%20Passed-10B981?style=for-the-badge)](./tests)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue?style=for-the-badge)](#license)

**Transform any business idea or target market into a complete, consulting-grade strategy package — powered by 6 specialized AI experts, a dedicated Arabic/English Chatbot UI, persistent local memory, and mathematically verified financial modeling.**

---

## 🌐 Live Demo

- **Production App:** https://intelligent-multi-expert-system-for.vercel.app/
- **Main Branch Preview:** https://intelligent-multi-expert-syste-git-6f76f0-muzansiddigs-projects.vercel.app/
- **Health Check Endpoint:** https://intelligent-multi-expert-system-for.vercel.app/api/health

> **Local vs. Cloud Mode:**
> - **Downloaded Locally (`python web.py` / `python main.py`):** Runs **100% free** using local **Ollama** — no API keys required.
> - **Cloud Server (Vercel Live Demo):** Prompts each visitor privately for their own **OpenAI API key** (stored only in the user's browser `sessionStorage`, never shared across visitors), or uses `OPENAI_API_KEY` if configured in Vercel Environment Variables.

---

## ✨ Key Features

- **💬 Dedicated Arabic / English Business Chatbot UI:** Clean, code-free conversational interface with RTL Arabic default and 1-click toggle to English.
- **🧠 Persistent Local Device Memory (SQLite WAL):** Automatically saves all past conversations and strategy reports in a local SQLite database (`data/memory.db`) so the advisor remembers your previous projects across restarts and supports follow-up questions.
- **🤖 6 Orchestrated AI Experts:** Sequential multi-expert pipeline with live real-time streaming (SSE) generating 6 structured Markdown reports + Executive Summary + QA Scorecard.
- **💰 Deterministic Multi-Scenario Financial Engine:** Computes mathematically verified **Conservative / Base / Optimistic** 3–5 year projections, **LTV**, **CAC**, **LTV:CAC**, **Payback Period**, **Break-Even Month**, **ROI %**, and **CAGR %** via Python instead of error-prone LLM mental math.
- **🔎 Free Live Web Intelligence:** Zero-API-key DuckDuckGo search (`FreeWebSearchTool`) and SSRF-protected webpage text extraction (`SafeWebScraperTool`).
- **🛡️ Built-in 5-Pillar Quality Assurance:** Automated guardrails verify cited sources, financial metrics, timelines, cross-agent alignment, zero raw code leakage, and zero lazy placeholders — scoring every report from `0` to `100`.
- **🔒 Production-Hardened Security & Reliability:** Same-origin CSRF validation, SSRF private/loopback IP blocking, CSP / `X-Frame-Options` / `X-Content-Type-Options` headers, request size caps (`413`), concurrency throttling (`429`), and bounded memory buffers.

---

## 🤖 Meet Your 6 AI Experts

| # | Expert | Core Responsibility | Output Report |
| :-: | :--- | :--- | :--- |
| 1 | **🎯 Chief Strategy Officer** | TAM/SAM/SOM sizing, segmentation, top-10 competitor SWOT, entry roadmap | `01_market_analysis_report.md` |
| 2 | **📈 Growth Marketing Director** | 5 acquisition channels, projected CAC, ABM (top 50 accounts), 90-day plan | `02_marketing_strategy_plan.md` |
| 3 | **💰 Revenue Analytics Specialist** | Verified multi-scenario 5-year model, unit economics, pricing, ROI, break-even | `03_financial_model.md` |
| 4 | **🤝 VP of Sales Operations** | Qualified prospect table, decision-maker mapping, outreach playbooks, funnel KPIs | `04_sales_operations_plan.md` |
| 5 | **⚙️ Technical Solutions Architect** | Tech stack analysis, API integration matrix, automation ROI, phased roadmap | `05_technical_implementation_guide.md` |
| 6 | **📊 Chief Operating Officer** | Cross-agent consistency audit, Q1–Q4 execution roadmap, KPI dashboard, feedback loops | `06_operations_excellence_plan.md` |

Every completed run also generates **`00_executive_summary.md`** and **`qa_validation_report.json`** inside `outputs/<market>_<timestamp>/`.

---

## 🏗️ System Architecture

```mermaid
flowchart LR
    U["User (Web Chatbot / CLI)"] --> A1["1. Chief Strategy Officer"]
    A1 --> A2["2. Growth Marketing Director"]
    A2 --> A3["3. Revenue Analytics Specialist"]
    A3 --> A4["4. VP of Sales Operations"]
    A4 --> A5["5. Technical Solutions Architect"]
    A5 --> A6["6. Chief Operating Officer"]
    A6 --> QA["5-Pillar QA Audit & Executive Summary"]
    QA --> DB["Local SQLite WAL Memory & Reports"]
```

---

## 🛠️ Installation & Quick Start (Local — 100% Free)

### Prerequisites
- **Python `3.10 – 3.13`**
- **`uv`** (recommended) or **`pip`**
- **[Ollama](https://ollama.com)** for free local LLM execution *(optional if using OpenAI)*

### 1. Clone & Install

```bash
git clone https://github.com/muzansiddig/Intelligent-multi-expert-system-for-business-market-analysis.git
cd Intelligent-multi-expert-system-for-business-market-analysis

# Lightweight install (~15 MB — recommended)
uv sync
# Or with pip:
pip install -r requirements.txt

# Optional: install full CrewAI orchestration extras for local CLI
uv sync --extra crew
```

### 2. Pull a Free Local Model (Ollama)

```bash
ollama pull llama3.2
# Recommended for higher quality Arabic & English reports:
ollama pull qwen3:8b
```

### 3. Launch the Dedicated Web Chatbot

```bash
# Start Web UI (opens http://127.0.0.1:8000 automatically)
uv run python web.py

# Or start in the background so your terminal stays free:
uv run python web.py --background
```

---

## 🚀 CLI Usage

```bash
# Check environment readiness (Ollama / LLM / free tools)
uv run python main.py --check-env

# Basic market analysis (free local Ollama, auto-detected)
uv run python main.py --market "Digital Marketing Agencies" --region "North America"

# Fast mode for local CPUs with live token streaming
uv run python main.py --market "Digital Marketing Agencies" --region "North America" --fast

# Full customization (Arabic or English reports)
uv run python main.py --market "SaaS Companies" \
                      --region "Global" \
                      --timeframe "2025-2026" \
                      --focus "B2B Enterprise" \
                      --lang "Arabic"

# Optional: run with OpenAI instead of local Ollama
uv run python main.py --market "SaaS Companies" --provider openai --model "openai/gpt-4o-mini" --openai-api-key "sk-..."
```

### Optional Configuration
- Edit [`config.yaml`](./config.yaml) to customize default market, region, timeframe, language, model, streaming, and QA thresholds.
- Copy [`.env.example`](./.env.example) to `.env` if you want to store optional cloud API keys (`OPENAI_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`) locally.

---

## ✅ Quality Assurance & Verification Benchmarks

Run the full automated test suite:

```bash
python -m pytest -v
```

| Verification Area | Evidence / Result |
| :--- | :--- |
| **Automated Test Suite** | **44 / 44 passed** (Functional, Math, Integration, Security, Reliability, UX/a11y) |
| **Property-Based Math QA** | **200 / 200** randomized financial models verified against closed-form reference formulas |
| **Mutation Testing** | **6 / 6 killed (100% Mutation Kill Score)** across math, SSRF, CSRF, QA, and SQLite guards |
| **Graduated Load & Stress** | **10 → 50 → 100 → 250 → 500** concurrent users with **0 errors**, `591.2 ops/s`, peak RAM **`1.52 MB`** |
| **Security Controls** | SSRF private-IP block, Same-Origin CSRF, CSP/X-Frame/nosniff headers, DOM XSS elimination, `413`/`429` guards |

---

## 📁 Project Structure

```text
├── main.py                              # Root CLI & Vercel ASGI entrypoint (`app`)
├── web.py                               # Local Web Chatbot launcher (--background supported)
├── config.yaml                          # User-editable defaults, LLM, tools & QA settings
├── requirements.txt                     # Lightweight pip dependencies (~15 MB)
├── pyproject.toml                       # Package & optional CrewAI extras configuration
├── src/enterprise_market_intelligence_system___multi_expert_ai/
│   ├── config/
│   │   ├── agents.yaml                  # 6 specialized expert personas
│   │   └── tasks.yaml                   # 6 chained tasks with context dependencies
│   ├── tools/
│   │   ├── web_search_tool.py           # Free DuckDuckGo web search (zero API keys)
│   │   ├── web_scraper_tool.py          # Free SSRF-protected webpage text extractor
│   │   └── financial_calculator_tool.py # Deterministic multi-scenario financial engine
│   ├── web/
│   │   └── index.html                   # Arabic/English Chatbot UI + Results Reader
│   ├── config_loader.py                 # Config loader, Ollama auto-detect & cloud LLM resolver
│   ├── crew.py                          # CrewAI @CrewBase orchestration (local --extra crew)
│   ├── serverless_engine.py             # Lightweight streaming 6-expert engine (Vercel)
│   ├── memory_store.py                  # Persistent SQLite WAL local memory store
│   ├── quality_assurance.py             # 5-pillar QA guardrails & Executive Summary generator
│   ├── web_app.py                       # Starlette ASGI server, SSE streaming & security middleware
│   └── main.py                          # CLI dispatcher & CrewAI command entrypoints
└── tests/                               # 44 functional, math, property, security & reliability tests
```

---

## 📄 License

This project is licensed under the **MIT License**.

## 📞 Contact

- **GitHub:** [@muzansiddig](https://github.com/muzansiddig)
- **Email:** muzansiddiv11@gmail.com
