import os

from crewai import LLM
from crewai import Agent, Crew, Process, Task
from crewai.project import CrewBase, agent, crew, task
from crewai_tools import (
	ScrapeWebsiteTool,
	JinaScrapeWebsiteTool
)






@CrewBase
class EnterpriseMarketIntelligenceSystemMultiExpertAiCrew:
    """EnterpriseMarketIntelligenceSystemMultiExpertAi crew"""

    
    @agent
    def chief_strategy_officer(self) -> Agent:
        
        
        return Agent(
            config=self.agents_config["chief_strategy_officer"],
            
            
            tools=[				ScrapeWebsiteTool(),
				JinaScrapeWebsiteTool()],
            reasoning=False,
            max_reasoning_attempts=None,
            inject_date=True,
            allow_delegation=False,
            max_iter=25,
            max_rpm=None,
            
            
            max_execution_time=None,
            llm=LLM(
                model="openai/gpt-4o-mini",
                
                
            ),
            
        )
        
    
    @agent
    def growth_marketing_director(self) -> Agent:
        
        
        return Agent(
            config=self.agents_config["growth_marketing_director"],
            
            
            tools=[				ScrapeWebsiteTool(),
				JinaScrapeWebsiteTool()],
            reasoning=False,
            max_reasoning_attempts=None,
            inject_date=True,
            allow_delegation=False,
            max_iter=25,
            max_rpm=None,
            
            
            max_execution_time=None,
            llm=LLM(
                model="openai/gpt-4o-mini",
                
                
            ),
            
        )
        
    
    @agent
    def revenue_analytics_specialist(self) -> Agent:
        
        
        return Agent(
            config=self.agents_config["revenue_analytics_specialist"],
            
            
            tools=[				ScrapeWebsiteTool(),
				JinaScrapeWebsiteTool()],
            reasoning=False,
            max_reasoning_attempts=None,
            inject_date=True,
            allow_delegation=False,
            max_iter=25,
            max_rpm=None,
            
            
            max_execution_time=None,
            llm=LLM(
                model="openai/gpt-4o-mini",
                
                
            ),
            
        )
        
    
    @agent
    def vp_of_sales_operations(self) -> Agent:
        
        
        return Agent(
            config=self.agents_config["vp_of_sales_operations"],
            
            
            tools=[				ScrapeWebsiteTool(),
				JinaScrapeWebsiteTool()],
            reasoning=False,
            max_reasoning_attempts=None,
            inject_date=True,
            allow_delegation=False,
            max_iter=25,
            max_rpm=None,
            
            
            max_execution_time=None,
            llm=LLM(
                model="openai/gpt-4o-mini",
                
                
            ),
            
        )
        
    
    @agent
    def technical_solutions_architect(self) -> Agent:
        
        
        return Agent(
            config=self.agents_config["technical_solutions_architect"],
            
            
            tools=[				ScrapeWebsiteTool(),
				JinaScrapeWebsiteTool()],
            reasoning=False,
            max_reasoning_attempts=None,
            inject_date=True,
            allow_delegation=False,
            max_iter=25,
            max_rpm=None,
            
            
            max_execution_time=None,
            llm=LLM(
                model="openai/gpt-4o-mini",
                
                
            ),
            
        )
        
    
    @agent
    def chief_operating_officer(self) -> Agent:
        
        
        return Agent(
            config=self.agents_config["chief_operating_officer"],
            
            
            tools=[				ScrapeWebsiteTool(),
				JinaScrapeWebsiteTool()],
            reasoning=False,
            max_reasoning_attempts=None,
            inject_date=True,
            allow_delegation=False,
            max_iter=25,
            max_rpm=None,
            
            
            max_execution_time=None,
            llm=LLM(
                model="openai/gpt-4o-mini",
                
                
            ),
            
        )
        
    

    
    @task
    def strategic_market_intelligence(self) -> Task:
        return Task(
            config=self.tasks_config["strategic_market_intelligence"],
            markdown=False,
            
            
        )
    
    @task
    def growth_marketing_strategy(self) -> Task:
        return Task(
            config=self.tasks_config["growth_marketing_strategy"],
            markdown=False,
            
            
        )
    
    @task
    def financial_modeling_revenue_optimization(self) -> Task:
        return Task(
            config=self.tasks_config["financial_modeling_revenue_optimization"],
            markdown=False,
            
            
        )
    
    @task
    def advanced_sales_intelligence_execution(self) -> Task:
        return Task(
            config=self.tasks_config["advanced_sales_intelligence_execution"],
            markdown=False,
            
            
        )
    
    @task
    def technical_solutions_integration_architecture(self) -> Task:
        return Task(
            config=self.tasks_config["technical_solutions_integration_architecture"],
            markdown=False,
            
            
        )
    
    @task
    def operational_excellence_feedback_integration(self) -> Task:
        return Task(
            config=self.tasks_config["operational_excellence_feedback_integration"],
            markdown=False,
            
            
        )
    

    @crew
    def crew(self) -> Crew:
        """Creates the EnterpriseMarketIntelligenceSystemMultiExpertAi crew"""

        return Crew(
            agents=self.agents,  # Automatically created by the @agent decorator
            tasks=self.tasks,  # Automatically created by the @task decorator
            process=Process.sequential,
            verbose=True,

            chat_llm=LLM(model="openai/gpt-4o-mini"),
        )


