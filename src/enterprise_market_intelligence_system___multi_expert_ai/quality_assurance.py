"""Built-in Quality Assurance guardrails and post-run report auditing."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from .config_loader import QualityAssuranceConfig

REPORT_FILES: Dict[str, Tuple[str, str]] = {
    "strategic_market_intelligence": (
        "01_market_analysis_report.md",
        "Market Analysis Report",
    ),
    "growth_marketing_strategy": (
        "02_marketing_strategy_plan.md",
        "Marketing Strategy Plan",
    ),
    "financial_modeling_revenue_optimization": (
        "03_financial_model.md",
        "Financial Model",
    ),
    "advanced_sales_intelligence_execution": (
        "04_sales_operations_plan.md",
        "Sales Operations Plan",
    ),
    "technical_solutions_integration_architecture": (
        "05_technical_implementation_guide.md",
        "Technical Implementation Guide",
    ),
    "operational_excellence_feedback_integration": (
        "06_operations_excellence_plan.md",
        "Operations Excellence Plan",
    ),
}

URL_PATTERN = re.compile(r"https?://[^\s\)\]>]+", re.IGNORECASE)
SOURCE_SECTION_PATTERN = re.compile(
    r"(sources?|references?|citations?|assumptions?|مصادر|المراجع|افتراضات)",
    re.IGNORECASE,
)
TIMELINE_PATTERN = re.compile(
    r"(month\s*\d+|week\s*\d+|q[1-4]\b|quarter\s*\d+|phase\s*\d+|30[- ]day|60[- ]day|90[- ]day|year\s*\d+|roadmap|timeline|الشهر|الأسبوع|الربع|المرحلة|خارطة|جدول زمني|90 يوم|30 يوم)",
    re.IGNORECASE,
)
CODE_LEAK_PATTERN = re.compile(
    r"(```(?:python|py|javascript|js|sql|bash|sh)\b|^\s*import\s+(?:pandas|numpy|requests|matplotlib)\b)",
    re.IGNORECASE | re.MULTILINE,
)
PLACEHOLDER_PATTERN = re.compile(
    r"(^\s*\.\.\.\s*$|\[insert\s|\[your\s|\[company\s|\bTBD\b|lorem ipsum|No live web search results were returned|Web search unavailable for query)",
    re.IGNORECASE | re.MULTILINE,
)


def _extract_raw_text(task_output: Any) -> str:
    """Safely extract raw string text from a CrewAI TaskOutput or plain string."""
    if isinstance(task_output, str):
        return task_output
    raw = getattr(task_output, "raw", None)
    if isinstance(raw, str):
        return raw
    return str(task_output or "")


def _word_count(text: str) -> int:
    return len(re.findall(r"\b\w+\b", text))


def _contains_any(text: str, keywords: List[str]) -> bool:
    lowered = text.lower()
    return any(kw.lower() in lowered for kw in keywords)


def _missing_groups(text: str, groups: Dict[str, List[str]]) -> List[str]:
    missing = []
    for label, keywords in groups.items():
        if not _contains_any(text, keywords):
            missing.append(label)
    return missing


def build_task_guardrail(
    task_name: str, qa_config: QualityAssuranceConfig
) -> Callable[[Any], Tuple[bool, Any]]:
    """
    Build a CrewAI Task guardrail function returning Tuple[bool, Any].

    Implements the 5 built-in QA validations described in README.md:
      1. Data source verification
      2. Cross-agent recommendation validation
      3. Financial model accuracy checks
      4. Strategy feasibility assessment
      5. Implementation timeline verification
    """

    def _guardrail(task_output: Any) -> Tuple[bool, Any]:
        raw = _extract_raw_text(task_output).strip()
        issues: List[str] = []

        words = _word_count(raw)
        if words < qa_config.min_word_count:
            issues.append(
                f"Output too brief ({words} words; minimum {qa_config.min_word_count}). "
                "Provide detailed, actionable consulting-grade analysis."
            )

        if CODE_LEAK_PATTERN.search(raw):
            issues.append(
                "Report contains raw programming code (e.g. Python/pandas block). "
                "Remove all code blocks and present insights in clean Markdown tables and prose."
            )

        if PLACEHOLDER_PATTERN.search(raw):
            issues.append(
                "Report contains unfinished placeholders, ellipsis ('...'), or copied tool error messages. "
                "Complete every section with real substantive analysis."
            )

        if task_name == "strategic_market_intelligence":
            missing = _missing_groups(
                raw,
                {
                    "TAM / market sizing": ["tam", "market size", "billion", "million", "cagr", "حجم السوق", "مليار", "مليون", "نمو"],
                    "competitive analysis / SWOT": ["competitor", "swot", "positioning", "players", "منافس", "المنافسين", "نقاط القوة"],
                    "segmentation & entry strategy": ["segment", "entry", "recommendation", "risk", "شرائح", "تجزئة", "توصيات", "مخاطر"],
                },
            )
            if missing:
                issues.append(f"Missing required sections: {', '.join(missing)}.")
            if qa_config.require_sources and not (
                URL_PATTERN.search(raw) or SOURCE_SECTION_PATTERN.search(raw)
            ):
                issues.append(
                    "Data source verification failed: include cited source URLs or an explicit Sources/Assumptions section."
                )

        elif task_name == "growth_marketing_strategy":
            missing = _missing_groups(
                raw,
                {
                    "acquisition channels & CAC": ["channel", "cac", "acquisition", "roi", "قنوات", "استحواذ", "تسويق"],
                    "ABM & content plan": ["abm", "account-based", "content", "campaign", "محتوى", "حملات", "حسابات"],
                    "messaging & KPIs": ["messaging", "value proposition", "kpi", "conversion", "رسالة", "مؤشرات", "تحويل", "القيمة"],
                },
            )
            if missing:
                issues.append(f"Missing marketing sections: {', '.join(missing)}.")
            if qa_config.require_timeline and not TIMELINE_PATTERN.search(raw):
                issues.append(
                    "Implementation timeline verification failed: include a 90-day or phased marketing launch timeline."
                )

        elif task_name == "financial_modeling_revenue_optimization":
            if qa_config.require_financial_metrics:
                missing = _missing_groups(
                    raw,
                    {
                        "multi-scenario projections (conservative/base/optimistic)": [
                            "conservative",
                            "optimistic",
                            "متحفظ",
                            "متفائل",
                            "أساسي",
                            "سيناريو",
                        ],
                        "unit economics (LTV & CAC)": ["ltv", "cac", "تكلفة الاستحواذ", "قيمة العميل"],
                        "ROI & break-even analysis": ["roi", "break-even", "breakeven", "payback", "العائد", "التعادل", "الاسترداد"],
                        "numeric currency/percentage figures": ["$", "%", "usd", "دولار", "ريال"],
                    },
                )
                if missing:
                    issues.append(
                        f"Financial model accuracy check failed — missing: {', '.join(missing)}."
                    )
                if not re.search(r"\d", raw):
                    issues.append("Financial model must include concrete numeric projections.")

        elif task_name == "advanced_sales_intelligence_execution":
            missing = _missing_groups(
                raw,
                {
                    "prospect intelligence": ["prospect", "company", "account", "target", "عملاء", "شركات", "محتمل"],
                    "decision-maker mapping": ["decision-maker", "decision maker", "buyer", "persona", "vp", "cto", "cmo", "ceo", "صناع القرار", "المدير"],
                    "outreach & sales playbook": ["outreach", "playbook", "objection", "pipeline", "conversion", "تواصل", "مبيعات", "اعتراضات"],
                },
            )
            if missing:
                issues.append(f"Missing sales operations sections: {', '.join(missing)}.")

        elif task_name == "technical_solutions_integration_architecture":
            missing = _missing_groups(
                raw,
                {
                    "technology stack & architecture": ["stack", "architecture", "api", "integration", "تقنية", "بنية", "تكامل", "برمجي"],
                    "automation & feasibility": ["automation", "scalab", "security", "feasib", "requirement", "أتمتة", "أمان", "توسع", "جدوى"],
                },
            )
            if missing:
                issues.append(
                    f"Strategy feasibility assessment failed — missing: {', '.join(missing)}."
                )
            if qa_config.require_timeline and not TIMELINE_PATTERN.search(raw):
                issues.append(
                    "Implementation timeline verification failed: include phased technical milestones/timelines."
                )

        elif task_name == "operational_excellence_feedback_integration":
            # Cross-agent validation: ensure COO actually integrates all 5 upstream functions
            missing = _missing_groups(
                raw,
                {
                    "strategy alignment": ["strategy", "market", "positioning", "استراتيجية", "السوق"],
                    "marketing alignment": ["marketing", "acquisition", "campaign", "تسويق", "حملات"],
                    "finance alignment": ["financial", "revenue", "roi", "budget", "مالي", "إيرادات", "ميزانية"],
                    "sales alignment": ["sales", "pipeline", "prospect", "مبيعات", "عملاء"],
                    "technical alignment": ["technical", "integration", "automation", "tech", "تقني", "أتمتة", "تكامل"],
                    "KPIs & feedback loops": ["kpi", "feedback", "metric", "dashboard", "مؤشرات", "تغذية راجعة", "أداء"],
                },
            )
            if missing:
                issues.append(
                    f"Cross-agent recommendation validation failed — missing integration of: {', '.join(missing)}."
                )
            if qa_config.require_timeline and not TIMELINE_PATTERN.search(raw):
                issues.append(
                    "Implementation timeline verification failed: include an execution roadmap with milestones."
                )

        if issues:
            return (False, " ".join(issues))
        return (True, raw)

    _guardrail.__name__ = f"guardrail_{task_name}"
    return _guardrail


def audit_single_output(
    task_name: str, text: str, qa_config: QualityAssuranceConfig
) -> Dict[str, Any]:
    """Run QA checks on one task output and return structured audit metrics + quality score."""
    guardrail = build_task_guardrail(task_name, qa_config)
    passed, feedback = guardrail(text)
    urls = sorted(set(URL_PATTERN.findall(text)))
    words = _word_count(text)
    has_code_leak = bool(CODE_LEAK_PATTERN.search(text))
    has_placeholders = bool(PLACEHOLDER_PATTERN.search(text))
    has_timeline = bool(TIMELINE_PATTERN.search(text))

    # Compute transparent 0-100 quality score
    score = 100
    if words < qa_config.min_word_count:
        score -= 35
    if has_code_leak:
        score -= 25
    if has_placeholders:
        score -= 25
    if not passed:
        score = min(score, 65)
        if score == 100:
            score = 60
    score = max(0, score)

    return {
        "task": task_name,
        "report_title": REPORT_FILES.get(task_name, ("", task_name))[1],
        "report_file": REPORT_FILES.get(task_name, ("", ""))[0],
        "passed": passed,
        "quality_score": score,
        "word_count": words,
        "cited_urls_count": len(urls),
        "has_timeline": has_timeline,
        "has_code_leak": has_code_leak,
        "has_placeholders": has_placeholders,
        "feedback": "All checks passed." if passed else str(feedback),
    }


def run_quality_audit(
    outputs_by_task: Dict[str, str], qa_config: QualityAssuranceConfig
) -> Dict[str, Any]:
    """Run full 5-point Quality Assurance audit across all completed reports."""
    task_audits = [
        audit_single_output(task_name, outputs_by_task.get(task_name, ""), qa_config)
        for task_name in REPORT_FILES
    ]
    passed_count = sum(1 for item in task_audits if item["passed"])
    total_count = len(task_audits)

    # Aggregate 5 README QA pillars
    market_text = outputs_by_task.get("strategic_market_intelligence", "")
    finance_text = outputs_by_task.get("financial_modeling_revenue_optimization", "")
    tech_text = outputs_by_task.get("technical_solutions_integration_architecture", "")
    ops_text = outputs_by_task.get("operational_excellence_feedback_integration", "")

    pillars = {
        "data_source_verification": bool(
            URL_PATTERN.search(market_text) or SOURCE_SECTION_PATTERN.search(market_text)
        ),
        "cross_agent_recommendation_validation": audit_single_output(
            "operational_excellence_feedback_integration", ops_text, qa_config
        )["passed"],
        "financial_model_accuracy_checks": audit_single_output(
            "financial_modeling_revenue_optimization", finance_text, qa_config
        )["passed"],
        "strategy_feasibility_assessment": audit_single_output(
            "technical_solutions_integration_architecture", tech_text, qa_config
        )["passed"],
        "implementation_timeline_verification": all(
            bool(TIMELINE_PATTERN.search(outputs_by_task.get(t, "")))
            for t in (
                "growth_marketing_strategy",
                "technical_solutions_integration_architecture",
                "operational_excellence_feedback_integration",
            )
        ),
    }

    avg_score = round(
        sum(item["quality_score"] for item in task_audits) / max(total_count, 1), 1
    )

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "passed_tasks": passed_count,
        "total_tasks": total_count,
        "overall_passed": passed_count == total_count,
        "average_quality_score": avg_score,
        "pillars": pillars,
        "tasks": task_audits,
    }


def write_executive_summary_and_qa(
    *,
    output_dir: Path,
    inputs: Dict[str, str],
    model_used: str,
    elapsed_seconds: float,
    outputs_by_task: Dict[str, str],
    qa_config: QualityAssuranceConfig,
) -> Tuple[Path, Path, Dict[str, Any]]:
    """Persist qa_validation_report.json and 00_executive_summary.md."""
    output_dir.mkdir(parents=True, exist_ok=True)
    audit = run_quality_audit(outputs_by_task, qa_config)

    qa_json_path = output_dir / "qa_validation_report.json"
    qa_json_path.write_text(json.dumps(audit, indent=2), encoding="utf-8")

    # Ensure every individual report file exists even if a task returned text without writing
    for task_name, (filename, title) in REPORT_FILES.items():
        report_path = output_dir / filename
        if not report_path.exists() and outputs_by_task.get(task_name):
            report_path.write_text(
                f"# {title}\n\n{outputs_by_task[task_name]}\n",
                encoding="utf-8",
            )

    def _badge(ok: bool) -> str:
        return "PASS" if ok else "REVIEW NEEDED"

    pillars = audit["pillars"]
    lines = [
        f"# Executive Strategy & Market Intelligence Summary: {inputs.get('target_market', '')}",
        "",
        "## Analysis Parameters",
        f"- **Target Market:** {inputs.get('target_market', 'N/A')}",
        f"- **Region:** {inputs.get('region', 'N/A')}",
        f"- **Timeframe:** {inputs.get('timeframe', 'N/A')}",
        f"- **Strategic Focus:** {inputs.get('focus', 'N/A')}",
        f"- **LLM Model Used:** `{model_used}`",
        f"- **Total Runtime:** {elapsed_seconds:.1f} seconds",
        f"- **Generated (UTC):** {audit['generated_at_utc']}",
        "",
        "## Generated Deliverables",
        "",
        "| # | Report | File | Words | Cited URLs | QA Status |",
        "| :---: | :--- | :--- | ---: | ---: | :---: |",
    ]

    for idx, item in enumerate(audit["tasks"], start=1):
        lines.append(
            f"| {idx} | {item['report_title']} | `{item['report_file']}` | "
            f"{item['word_count']:,} | {item['cited_urls_count']} | {_badge(item['passed'])} |"
        )

    lines.extend(
        [
            "",
            "## Built-in Quality Assurance Verification",
            "",
            f"- **Data Source Verification:** {_badge(pillars['data_source_verification'])}",
            f"- **Cross-Agent Recommendation Validation:** {_badge(pillars['cross_agent_recommendation_validation'])}",
            f"- **Financial Model Accuracy Checks:** {_badge(pillars['financial_model_accuracy_checks'])}",
            f"- **Strategy Feasibility Assessment:** {_badge(pillars['strategy_feasibility_assessment'])}",
            f"- **Implementation Timeline Verification:** {_badge(pillars['implementation_timeline_verification'])}",
            "",
            f"**Overall QA Result:** {audit['passed_tasks']}/{audit['total_tasks']} reports passed all checks.",
            "",
        ]
    )

    # Append any QA notes for items needing review
    review_items = [t for t in audit["tasks"] if not t["passed"]]
    if review_items:
        lines.append("### QA Notes")
        for item in review_items:
            lines.append(f"- **{item['report_title']}:** {item['feedback']}")
        lines.append("")

    # Append executive highlight snippet from COO's final unified plan
    coo_text = outputs_by_task.get("operational_excellence_feedback_integration", "").strip()
    if coo_text:
        preview = coo_text[:3000]
        if len(coo_text) > 3000:
            preview = preview.rstrip() + "\n\n*(See `06_operations_excellence_plan.md` for full plan.)*"
        lines.extend(
            [
                "## Unified Operations & Executive Highlights",
                "",
                preview,
                "",
            ]
        )

    summary_path = output_dir / "00_executive_summary.md"
    summary_path.write_text("\n".join(lines), encoding="utf-8")
    return summary_path, qa_json_path, audit
