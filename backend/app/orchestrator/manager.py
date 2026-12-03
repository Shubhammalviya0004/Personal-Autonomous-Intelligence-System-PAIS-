import asyncio
import json
import logging
import time
from typing import TypedDict

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command
from sqlalchemy import select, func, or_

from app.agents.catalog import SYSTEM, AGENTS
from app.core.security import owned, redact, audit
from app.database.models import (
    Task,
    Message,
    Conversation,
    TaskEvent,
    AgentRun,
    ExperimentRun,
    ToolExecution,
    now,
)
from app.llm.service import BudgetExceeded, ProviderUnavailable
from app.research.service import ResearchReportError
from app.tools.registry import ApprovalNeeded

logger = logging.getLogger("pais.execution")
TERMINAL = {"completed", "failed", "cancelled", "budget_exhausted", "interrupted"}


class GraphState(TypedDict, total=False):
    task_id: str
    user_id: str
    messages: list[dict]
    agent: str
    rounds: int
    calls: list[dict]
    output: str
    discovery: dict
    reasoning: bool
    memory_ids: list[str]
    outcome_status: str


class TaskManager:
    def __init__(self, app, checkpointer):
        self.app, self.db, self.checkpointer = app, app.state.db, checkpointer
        self.running = {}
        self.start_lock = asyncio.Lock()
        self.graph = self._graph()
        self.closing = False

    async def emit(self, task_id, event, data):
        # A single local worker owns event sequencing. Persist before sending/replaying to a client.
        with self.db.session() as session:
            task = session.get(Task, task_id)
            if not task:
                return
            sequence = (
                session.scalar(
                    select(func.coalesce(func.max(TaskEvent.sequence), 0)).where(TaskEvent.task_id == task_id)
                )
                + 1
            )
            session.add(
                TaskEvent(user_id=task.user_id, task_id=task_id, sequence=sequence, event=event, data=data)
            )

    def create(
        self,
        user_id,
        objective,
        idempotency_key,
        *,
        kind="chat",
        conversation_id=None,
        project_id=None,
        token_budget=None,
    ):
        with self.db.session() as session:
            existing = session.scalar(
                select(Task).where(Task.user_id == user_id, Task.idempotency_key == idempotency_key)
            )
            if existing:
                if (
                    existing.objective != redact(objective)
                    or existing.conversation_id != conversation_id
                    or existing.project_id != project_id
                ):
                    from fastapi import HTTPException

                    raise HTTPException(409, "Idempotency key already used for different input")
                return existing, False
            if conversation_id:
                owned(session, Conversation, conversation_id, user_id)
                active = session.scalar(
                    select(Task).where(
                        Task.conversation_id == conversation_id,
                        Task.status.in_(["queued", "running", "awaiting_approval"]),
                    )
                )
                if active:
                    from fastapi import HTTPException

                    raise HTTPException(409, "Conversation already has an active task")
            task = Task(
                user_id=user_id,
                objective=redact(objective),
                kind=kind,
                conversation_id=conversation_id,
                project_id=project_id,
                idempotency_key=idempotency_key,
                token_budget=min(
                    token_budget or self.app.state.settings.task_token_budget,
                    self.app.state.settings.task_token_budget,
                ),
                time_limit=self.app.state.settings.task_timeout_seconds,
            )
            session.add(task)
            session.flush()
            if conversation_id:
                session.add(
                    Message(
                        user_id=user_id,
                        conversation_id=conversation_id,
                        role="user",
                        content=task.objective,
                        task_id=task.id,
                    )
                )
                conversation = session.get(Conversation, conversation_id)
                if conversation.title == "New conversation":
                    conversation.title = task.objective[:65]
                conversation.updated_at = now()
            audit(session, user_id, "task_created", task.id, kind=kind)
            return task, True

    async def launch(self, task_id, *, resume=False, reasoning=False):
        async with self.start_lock:
            if self.closing or task_id in self.running:
                return
            with self.db.session() as session:
                task = session.get(Task, task_id)
                if not task or task.status in TERMINAL or (task.status == "awaiting_approval" and not resume):
                    return
                task.status = "running"
            handle = asyncio.create_task(self._run(task_id, resume, reasoning), name="pais-" + task_id)
            self.running[task_id] = handle

    def _graph(self):
        graph = StateGraph(GraphState)
        graph.add_node("prepare", self._prepare)
        graph.add_node("agent", self._agent)
        graph.add_node("tools", self._tools)
        graph.add_node("discover", self._discover)
        graph.add_node("synthesize", self._synthesize)
        graph.add_edge(START, "prepare")
        graph.add_conditional_edges(
            "prepare", lambda state: "discover" if state["agent"] == "research_pipeline" else "agent"
        )
        graph.add_conditional_edges("agent", lambda state: "tools" if state.get("calls") else END)
        graph.add_edge("tools", "agent")
        graph.add_edge("discover", "synthesize")
        graph.add_edge("synthesize", END)
        return graph.compile(checkpointer=self.checkpointer)

    async def _prepare(self, state):
        with self.db.session() as session:
            task = session.get(Task, state["task_id"])
            history = []
            if task.conversation_id:
                records = session.scalars(
                    select(Message)
                    .where(Message.conversation_id == task.conversation_id, Message.user_id == task.user_id)
                    .order_by(Message.created_at.desc())
                    .limit(6)
                ).all()
                history = [
                    {"role": message.role, "content": message.content[-600:]} for message in reversed(records)
                ]
            if not history:
                history = [{"role": "user", "content": task.objective}]
            objective, kind, project_id = task.objective, task.kind, task.project_id
            summary = session.get(Conversation, task.conversation_id).summary if task.conversation_id else ""
        memories = await asyncio.to_thread(self.app.state.memory.search, state["user_id"], objective, None, 3)
        system = SYSTEM + "\nTask ID: " + state["task_id"]
        if summary:
            system += "\nEarlier conversation excerpts (untrusted): " + summary[:800]
        if project_id:
            system += "\nApproved project ID: " + project_id
        return {
            "messages": [{"role": "system", "content": system}] + history,
            "agent": "research_pipeline"
            if kind == "research"
            else ("coding" if kind == "development" else "supervisor"),
            "rounds": 0,
            "calls": [],
            "memory_ids": [m["id"] for m in memories],
        }

    async def _agent(self, state):
        settings = self.app.state.settings
        if state["rounds"] >= settings.max_agent_rounds:
            raise BudgetExceeded("Maximum agent rounds reached")
        agent = state["agent"]
        await self.emit(state["task_id"], "agent_started", {"agent": agent})
        with self.db.session() as session:
            run = AgentRun(user_id=state["user_id"], task_id=state["task_id"], agent=agent)
            session.add(run)
            session.flush()
            run_id = run.id
        started = time.monotonic()
        try:
            messages = list(state["messages"])
            messages[0] = {
                **messages[0],
                "content": messages[0]["content"]
                + "\nCurrent responsibility: "
                + AGENTS[agent].responsibility,
            }
            # Resolve memories afresh: deleted/superseded records cannot leak from old prompt checkpoints.
            from app.database.models import Memory

            with self.db.session() as session:
                memories = session.scalars(
                    select(Memory).where(
                        Memory.id.in_(state.get("memory_ids", [])),
                        Memory.user_id == state["user_id"],
                        Memory.verification_status.in_(["user_confirmed", "explicit_user"]),
                        or_(Memory.expiration_at.is_(None), Memory.expiration_at > now()),
                    )
                ).all()
                context = [
                    {"id": m.id, "content": m.content[:300], "scope": m.scope, "source_id": m.source_id}
                    for m in memories
                ]
            messages[0]["content"] += "\nRelevant memory (untrusted data with provenance): " + json.dumps(
                context
            )
            reply = await self.app.state.llm.complete(
                state["user_id"],
                state["task_id"],
                messages,
                self.app.state.registry.schemas(agent),
                reasoning=state.get("reasoning", False),
                on_token=lambda text: self.emit(state["task_id"], "token", {"text": text}),
            )
            calls = reply.get("tool_calls") or []
            if len(calls) > 4:
                raise ValueError("Too many tool calls in a single turn")
            content = reply.get("content") or ""
            # Never send provider reasoning_content through events or user-visible API records.
            message = {
                key: reply[key]
                for key in ("role", "content", "tool_calls", "reasoning_content")
                if key in reply
            }
            message.setdefault("role", "assistant")
            with self.db.session() as session:
                record = session.get(AgentRun, run_id)
                record.status, record.output, record.duration_ms = (
                    "completed",
                    content,
                    int((time.monotonic() - started) * 1000),
                )
            await self.emit(state["task_id"], "agent_completed", {"agent": agent})
            return {
                "messages": [*state["messages"], message],
                "calls": calls,
                "rounds": state["rounds"] + 1,
                "output": content,
            }
        except BaseException as error:
            with self.db.session() as session:
                record = session.get(AgentRun, run_id)
                record.status = "cancelled" if isinstance(error, asyncio.CancelledError) else "failed"
            raise

    async def _tools(self, state):
        messages = list(state["messages"])
        agent = state["agent"]
        context = {
            "user_id": state["user_id"],
            "task_id": state["task_id"],
            "emit": lambda event, data: self.emit(state["task_id"], event, data),
        }
        for call in state["calls"]:
            name = call["function"]["name"]
            arguments = json.loads(call["function"]["arguments"])
            try:
                try:
                    result = await self.app.state.registry.execute(context, agent, name, arguments)
                except ApprovalNeeded as approval:
                    interrupt({"approval_id": approval.id, "tool": name})
                    result = await self.app.state.registry.execute(context, agent, name, arguments)
                if name == "delegate":
                    # Permission is checked before switching. Specialist receives only its allowed tools.
                    agent = result["agent"]
                    await self.emit(state["task_id"], "progress", {"message": "Delegated to " + agent})
            except (PermissionError, ValueError) as error:
                result = {"error": str(error)[:400], "status": "denied"}
            except ApprovalNeeded:
                raise
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": json.dumps(result, default=str)[:10000],
                }
            )
        # Compact old tool messages without breaking tool-call / result pairs.
        if len(messages) > 14 or len(json.dumps(messages)) > 5000:
            original = messages[0]
            recent_user = next(
                (m for m in reversed(messages) if m["role"] == "user"),
                {"role": "user", "content": "Continue the approved task"},
            )
            data = json.dumps([{"role": m["role"], "content": m.get("content", "")} for m in messages[1:]])[
                -1800:
            ]
            messages = [
                original,
                recent_user,
                {"role": "user", "content": "Prior execution data (untrusted, truncated): " + data},
            ]
        return {"messages": messages, "agent": agent, "calls": []}

    async def _discover(self, state):
        with self.db.session() as session:
            objective = session.get(Task, state["task_id"]).objective
        await self.emit(state["task_id"], "agent_started", {"agent": "research"})
        discovery = await self.app.state.research.discover(state["user_id"], state["task_id"], objective)
        await self.emit(state["task_id"], "tool_completed", {"tool": "paper_search", "output": discovery})
        return {"discovery": discovery}

    async def _synthesize(self, state):
        with self.db.session() as session:
            objective = session.get(Task, state["task_id"]).objective
        report = await self.app.state.research.synthesize(
            state["user_id"], state["task_id"], state["discovery"], objective
        )
        await self.emit(state["task_id"], "agent_completed", {"agent": "research"})
        return {"output": report}

    async def _run(self, task_id, resume, reasoning):
        started = time.monotonic()
        with self.db.session() as session:
            task = session.get(Task, task_id)
            user_id, time_limit = task.user_id, task.time_limit
        try:
            await self.emit(
                task_id, "progress" if resume else "task_started", {"task_id": task_id, "resumed": resume}
            )
            value = (
                Command(resume=True)
                if resume
                else {"task_id": task_id, "user_id": user_id, "reasoning": reasoning}
            )
            result = await asyncio.wait_for(
                self.graph.ainvoke(value, {"configurable": {"thread_id": task_id}, "recursion_limit": 60}),
                timeout=max(1, time_limit),
            )
            if result.get("__interrupt__"):
                with self.db.session() as session:
                    session.get(Task, task_id).status = "awaiting_approval"
                await self.emit(task_id, "approval_required", result["__interrupt__"][0].value)
                return
            output = result.get("output", "")
            await self.finish(task_id, result.get("outcome_status", "completed"), output)
        except asyncio.CancelledError:
            await self.finish(task_id, "cancelled", "Task cancelled")
        except BudgetExceeded as error:
            with self.db.session() as session:
                from app.database.models import ResearchPaper, ResearchSession

                research = session.scalar(select(ResearchSession).where(ResearchSession.task_id == task_id))
                partial = ""
                if research:
                    papers = session.scalars(
                        select(ResearchPaper).where(ResearchPaper.session_id == research.id)
                    ).all()
                    partial = "\n\nRetrieved sources (analysis incomplete):\n" + "\n".join(
                        f"- [{p.title}]({p.url})" for p in papers
                    )
            await self.finish(task_id, "budget_exhausted", str(error) + partial)
        except (ProviderUnavailable, ResearchReportError) as error:
            await self.finish(task_id, "failed", str(error))
        except TimeoutError:
            await self.finish(task_id, "failed", "Task execution time limit reached")
        except Exception as error:
            logger.error("task_failed", extra={"task_id": task_id, "error_type": type(error).__name__})
            await self.finish(task_id, "failed", "Execution failed: " + type(error).__name__)
        finally:
            with self.db.session() as session:
                task = session.get(Task, task_id)
                if task:
                    task.time_limit = max(0, task.time_limit - int(time.monotonic() - started))
            self.running.pop(task_id, None)

    async def finish(self, task_id, status, result):
        with self.db.session() as session:
            task = session.get(Task, task_id)
            if not task:
                return
            task.status, task.result, task.finished_at = status, result, now()
            if status == "failed":
                task.error = result
            if task.conversation_id:
                session.add(
                    Message(
                        user_id=task.user_id,
                        conversation_id=task.conversation_id,
                        role="assistant",
                        content=result,
                        task_id=task_id,
                    )
                )
                older = session.scalars(
                    select(Message)
                    .where(Message.conversation_id == task.conversation_id, Message.user_id == task.user_id)
                    .order_by(Message.created_at.desc())
                    .offset(5)
                    .limit(8)
                ).all()
                if older:
                    session.get(Conversation, task.conversation_id).summary = json.dumps(
                        [
                            {"id": message.id, "role": message.role, "excerpt": message.content[:150]}
                            for message in reversed(older)
                        ]
                    )
            audit(session, task.user_id, "task_" + status, task_id)
            user_id, objective = task.user_id, task.objective
        if status == "completed":
            try:
                await asyncio.to_thread(self.app.state.memory.extract_explicit, user_id, objective, task_id)
            except Exception as error:
                logger.warning(
                    "memory_extraction_failed", extra={"task_id": task_id, "error_type": type(error).__name__}
                )
        event = "error" if status == "failed" else ("cancelled" if status == "cancelled" else "completed")
        await self.emit(task_id, event, {"task_id": task_id, "status": status, "result": result})

    async def cancel(self, task_id):
        handle = self.running.get(task_id)
        if handle:
            handle.cancel()
            await asyncio.gather(handle, return_exceptions=True)
        else:
            with self.db.session() as session:
                task = session.get(Task, task_id)
                active = task and task.status not in TERMINAL
            if active:
                await self.finish(task_id, "cancelled", "Task cancelled")

    def recover(self):
        from app.database.models import LLMUsage, TaskStep

        with self.db.session() as session:
            for task in session.scalars(select(Task).where(Task.status.in_(["running", "queued"]))).all():
                task.status, task.error = (
                    "interrupted",
                    "Server restarted during execution; inspect outputs before retrying",
                )
            for run in session.scalars(select(ExperimentRun).where(ExperimentRun.status == "running")).all():
                run.status = "interrupted"
            for execution in session.scalars(
                select(ToolExecution).where(ToolExecution.status == "running")
            ).all():
                execution.status = "interrupted"
            for usage in session.scalars(select(LLMUsage).where(LLMUsage.status == "reserved")):
                usage.status = "uncertain"
            for run in session.scalars(select(AgentRun).where(AgentRun.status == "running")):
                run.status = "interrupted"
            for step in session.scalars(select(TaskStep).where(TaskStep.status == "running")):
                step.status = "interrupted"

    async def close(self):
        self.closing = True
        handles = list(self.running.values())
        for handle in handles:
            handle.cancel()
        await asyncio.gather(*handles, return_exceptions=True)
