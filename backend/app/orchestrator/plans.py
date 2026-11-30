from typing import Literal
from pydantic import BaseModel, Field, model_validator
from app.agents.catalog import AGENTS


class StepPlan(BaseModel):
    id: str = Field(min_length=1, max_length=50)
    objective: str = Field(min_length=1, max_length=2000)
    agent: str
    dependencies: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)
    success_criteria: str = Field(min_length=1, max_length=2000)
    retry_limit: int = Field(default=1, ge=0, le=2)
    token_budget: int = Field(default=2000, ge=64, le=12000)
    time_limit: int = Field(default=60, ge=1, le=180)
    approval_required: bool = False
    status: Literal["pending", "running", "completed", "failed"] = "pending"


class TaskPlan(BaseModel):
    task_id: str
    objective: str
    subtasks: list[StepPlan] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def validate_dag(self):
        completed = set()
        for step in self.subtasks:
            if step.id in completed or not set(step.dependencies) <= completed:
                raise ValueError("Plan must be an ordered DAG with unique step IDs")
            if step.agent not in AGENTS:
                raise ValueError("Unknown agent")
            if not set(step.tools) <= set(AGENTS[step.agent].tools):
                raise ValueError("Agent requested unavailable tools")
            completed.add(step.id)
        return self
