"""Multi-expert CrewAI orchestration for Business Strategy & Market Intelligence."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from crewai import Agent, Crew, Process, Task
from crewai.agents.agent_builder.base_agent import BaseAgent
from crewai.project import CrewBase, agent, crew, task
from crewai.tools import BaseTool

from .config_loader import AppConfig, build_crewai_llm, load_app_config
from .quality_assurance import REPORT_FILES, build_task_guardrail
from .tools import (
    FinancialModelCalculatorTool,
    FreeWebSearchTool,
    SafeWebScraperTool,
)


@CrewBase
class EnterpriseMarketIntelligenceSystemMultiExpertAiCrew:
    """Orchestrates 6 specialized AI experts to deliver enterprise market analysis."""

    agents: List[BaseAgent]
    tasks: List[Task]

    agents_config = "config/agents.yaml"
    tasks_config = "config/tasks.yaml"

    def __init__(
        self,
        app_config: Optional[AppConfig] = None,
        output_dir: Optional[Path] = None,
    ) -> None:
        self.app_config = app_config or load_app_config()
        self.output_dir = output_dir
        self._llm = build_crewai_llm(self.app_config.llm)
        self._search_tool = FreeWebSearchTool(
            default_max_results=self.app_config.tools.max_search_results
        )
        self._scraper_tool = SafeWebScraperTool(
            timeout_seconds=self.app_config.tools.scrape_timeout_seconds,
            max_chars=self.app_config.tools.max_scrape_chars,
        )
        self._finance_tool = FinancialModelCalculatorTool()

    def _research_tools(self) -> List[BaseTool]:
        tools: List[BaseTool] = []
        if self.app_config.tools.web_search_enabled:
            tools.append(self._search_tool)
        if self.app_config.tools.web_scrape_enabled:
            tools.append(self._scraper_tool)
        return tools

    def _finance_tools(self) -> List[BaseTool]:
        tools: List[BaseTool] = []
        if self.app_config.tools.financial_calculator_enabled:
            tools.append(self._finance_tool)
        if self.app_config.tools.web_search_enabled:
            tools.append(self._search_tool)
        return tools

    def _build_agent(self, key: str, tools: List[BaseTool]) -> Agent:
        return Agent(
            config=self.agents_config[key],  # type: ignore[index]
            tools=tools,
            llm=self._llm,
            verbose=self.app_config.execution.verbose,
            reasoning=self.app_config.execution.reasoning,
            inject_date=True,
            allow_delegation=False,
            max_iter=self.app_config.execution.max_iter,
            max_rpm=self.app_config.execution.max_rpm,
            max_execution_time=self.app_config.execution.max_execution_time,
        )

    def _build_task(self, key: str) -> Task:
        kwargs = {
            "config": self.tasks_config[key],  # type: ignore[index]
            "markdown": True,
            "create_directory": True,
        }
        if self.output_dir is not None and key in REPORT_FILES:
            filename = REPORT_FILES[key][0]
            kwargs["output_file"] = str(self.output_dir / filename)
        if self.app_config.quality_assurance.enabled:
            kwargs["guardrail"] = build_task_guardrail(
                key, self.app_config.quality_assurance
            )
            kwargs["guardrail_max_retries"] = (
                self.app_config.quality_assurance.max_retries
            )
        return Task(**kwargs)

    @agent
    def chief_strategy_officer(self) -> Agent:
        return self._build_agent("chief_strategy_officer", self._research_tools())

    @agent
    def growth_marketing_director(self) -> Agent:
        return self._build_agent("growth_marketing_director", self._research_tools())

    @agent
    def revenue_analytics_specialist(self) -> Agent:
        return self._build_agent("revenue_analytics_specialist", self._finance_tools())

    @agent
    def vp_of_sales_operations(self) -> Agent:
        return self._build_agent("vp_of_sales_operations", self._research_tools())

    @agent
    def technical_solutions_architect(self) -> Agent:
        return self._build_agent(
            "technical_solutions_architect", self._research_tools()
        )

    @agent
    def chief_operating_officer(self) -> Agent:
        return self._build_agent("chief_operating_officer", self._finance_tools())

    @task
    def strategic_market_intelligence(self) -> Task:
        return self._build_task("strategic_market_intelligence")

    @task
    def growth_marketing_strategy(self) -> Task:
        return self._build_task("growth_marketing_strategy")

    @task
    def financial_modeling_revenue_optimization(self) -> Task:
        return self._build_task("financial_modeling_revenue_optimization")

    @task
    def advanced_sales_intelligence_execution(self) -> Task:
        return self._build_task("advanced_sales_intelligence_execution")

    @task
    def technical_solutions_integration_architecture(self) -> Task:
        return self._build_task("technical_solutions_integration_architecture")

    @task
    def operational_excellence_feedback_integration(self) -> Task:
        return self._build_task("operational_excellence_feedback_integration")

    @crew
    def crew(self) -> Crew:
        """Creates the EnterpriseMarketIntelligenceSystemMultiExpertAi crew."""
        return Crew(
            agents=self.agents,
            tasks=self.tasks,
            process=Process.sequential,
            verbose=self.app_config.execution.verbose,
            stream=self.app_config.execution.stream,
            chat_llm=self._llm,
        )
