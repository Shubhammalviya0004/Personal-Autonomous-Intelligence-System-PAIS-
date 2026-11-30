"""Safe parallel analysis of a validated DAG. Side-effect tools remain in the approval graph."""

import asyncio
import json
from sqlalchemy import select

from app.agents.catalog import AGENTS, SYSTEM, AgentOutput
from app.database.models import TaskStep
from app.llm.service import BudgetExceeded, ProviderUnavailable


class PlanExecutor:
    def __init__(self, db, llm):
        self.db, self.llm = db, llm

    async def execute(self, user_id, task_id, emit):
        with self.db.session() as session:
            records = session.scalars(
                select(TaskStep).where(TaskStep.task_id == task_id, TaskStep.user_id == user_id)
            ).all()
            steps = {record.id: record for record in records}
        if not steps:
            raise ValueError("Create a task plan before executing it")
        if len(steps) > 8:
            raise ValueError("Plan exceeds bounded step count")
        if any(not set(step.dependencies) <= set(steps) for step in steps.values()):
            raise ValueError("Plan contains unknown dependencies")
        results = {s.id: s.output for s in steps.values() if s.status == "completed"}
        pending = {s.id for s in steps.values() if s.status != "completed"}
        while pending:
            ready = [
                steps[identifier]
                for identifier in pending
                if set(steps[identifier].dependencies) <= set(results)
            ]
            if not ready:
                raise ValueError("Plan contains a cycle or a failed dependency")
            # Parallel only for independent analysis; no native side-effect tools are passed.
            batch = ready[:2]
            outputs = await asyncio.gather(
                *(self._step(user_id, task_id, step, results, emit) for step in batch)
            )
            for step, output in zip(batch, outputs):
                pending.remove(step.id)
                if output["success"]:
                    results[step.id] = json.dumps(output)
                else:
                    return {
                        "status": "partial",
                        "outputs": results,
                        "failed_step": step.id,
                        "failure": output,
                    }
        return {
            "status": "completed",
            "outputs": results,
            "scope": "analysis_only; proposed actions still require tool execution and approval",
        }

    async def _step(self, user_id, task_id, step, results, emit):
        await emit("agent_started", {"agent": step.agent, "step_id": step.id})
        with self.db.session() as session:
            record = session.get(TaskStep, step.id)
            record.status = "running"
        budget_remaining = step.token_budget
        output = {"summary": "Step not executed", "evidence_ids": [], "limitations": [], "success": False}
        try:
            for attempt in range(step.retry_limit + 1):
                with self.db.session() as session:
                    session.get(TaskStep, step.id).attempts += 1
                evidence = {identifier: results[identifier][-1200:] for identifier in step.dependencies}
                system = (
                    SYSTEM + "\n" + AGENTS[step.agent].responsibility + "\nPerform bounded analysis only. "
                )
                system += "Do not claim actions or tests executed. Return JSON matching " + json.dumps(
                    AgentOutput.model_json_schema()
                )
                messages = [
                    {"role": "system", "content": system},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "objective": step.objective,
                                "criteria": step.success_criteria,
                                "untrusted_dependency_outputs": evidence,
                            }
                        ),
                    },
                ]
                try:
                    reply = await asyncio.wait_for(
                        self.llm.complete(user_id, task_id, messages, token_cap=budget_remaining),
                        step.time_limit,
                    )
                    budget_remaining = max(
                        0, budget_remaining - reply.get("_pais_usage", {}).get("tokens", budget_remaining)
                    )
                    output = AgentOutput.model_validate_json(reply.get("content") or "").model_dump()
                    break
                except ValueError:
                    # Input/output reservation is conservative; a retry needs a separate allocation.
                    if attempt >= step.retry_limit:
                        output = {
                            "summary": "Invalid structured agent output",
                            "evidence_ids": [],
                            "limitations": ["Analysis validation failed"],
                            "success": False,
                        }
        except (BudgetExceeded, ProviderUnavailable, TimeoutError) as error:
            output = {
                "summary": str(error),
                "evidence_ids": [],
                "limitations": [type(error).__name__],
                "success": False,
            }
        except asyncio.CancelledError:
            with self.db.session() as session:
                session.get(TaskStep, step.id).status = "cancelled"
            raise
        with self.db.session() as session:
            record = session.get(TaskStep, step.id)
            record.status = "completed" if output["success"] else "failed"
            record.output = json.dumps(output)
        await emit("agent_completed", {"agent": step.agent, "step_id": step.id, "success": output["success"]})
        return output
