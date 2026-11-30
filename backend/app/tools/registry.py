import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable
from pydantic import BaseModel
from sqlalchemy import select, update

from app.core.security import digest, audit
from app.database.models import ApprovalRequest, ToolExecution, now


class ApprovalNeeded(Exception):
    def __init__(self, identifier):
        self.id = identifier


@dataclass
class Tool:
    name: str
    description: str
    schema: type[BaseModel]
    handler: Callable
    permissions: tuple[str, ...]
    risk: str = "read"
    timeout: int = 30
    retries: int = 0
    approval_required: bool = False
    output_schema: dict | None = None

    def native(self):
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.schema.model_json_schema(),
            },
        }


class ToolRegistry:
    def __init__(self, db):
        self.db, self.tools = db, {}

    def add(self, tool):
        if tool.name in self.tools:
            raise ValueError("Duplicate tool")
        self.tools[tool.name] = tool

    def schemas(self, agent):
        return [tool.native() for tool in self.tools.values() if agent in tool.permissions]

    async def execute(self, context, agent, name, arguments):
        tool = self.tools.get(name)
        if not tool or agent not in tool.permissions:
            raise PermissionError("Tool is not permitted for this agent")
        validated = tool.schema.model_validate(arguments).model_dump()
        arguments_hash = digest(validated)
        user_id, task_id = context["user_id"], context["task_id"]
        with self.db.session() as session:
            previous = session.scalar(
                select(ToolExecution).where(
                    ToolExecution.task_id == task_id,
                    ToolExecution.user_id == user_id,
                    ToolExecution.tool == name,
                    ToolExecution.input_hash == arguments_hash,
                    ToolExecution.status == "completed",
                )
            )
            if previous:
                return previous.output
            if tool.approval_required:
                approval = session.scalar(
                    select(ApprovalRequest).where(
                        ApprovalRequest.task_id == task_id,
                        ApprovalRequest.user_id == user_id,
                        ApprovalRequest.tool == name,
                        ApprovalRequest.arguments_hash == arguments_hash,
                    )
                )
                if not approval:
                    approval = ApprovalRequest(
                        user_id=user_id,
                        task_id=task_id,
                        tool=name,
                        arguments=validated,
                        arguments_hash=arguments_hash,
                        expires_at=(datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(),
                    )
                    session.add(approval)
                    session.flush()
                approval_id = approval.id
                status = approval.status
                if approval.expires_at < now():
                    status = "expired"
                if status == "pending":
                    # Commit before raising: approval records must survive a graph interrupt.
                    session.commit()
                    raise ApprovalNeeded(approval_id)
                if status in {"rejected", "expired"}:
                    return {"status": status, "message": "User approval was not granted"}
                consumed = session.execute(
                    update(ApprovalRequest)
                    .where(
                        ApprovalRequest.id == approval_id,
                        ApprovalRequest.used_at.is_(None),
                        ApprovalRequest.status == "approved",
                    )
                    .values(used_at=now())
                )
                if consumed.rowcount != 1:
                    raise PermissionError("Approval was already consumed")
            execution = ToolExecution(
                user_id=user_id, task_id=task_id, tool=name, status="running", input_hash=arguments_hash
            )
            session.add(execution)
            session.flush()
            execution_id = execution.id
            audit(session, user_id, "tool_started", task_id, tool=name, arguments_hash=arguments_hash)
        await context["emit"]("tool_started", {"tool": name})
        try:
            output = await asyncio.wait_for(tool.handler(context, **validated), timeout=tool.timeout)
            if not isinstance(output, dict):
                raise ValueError("Tool output must be a JSON object")
            with self.db.session() as session:
                record = session.get(ToolExecution, execution_id)
                record.status, record.output = "completed", output
                audit(session, user_id, "tool_completed", task_id, tool=name)
            await context["emit"]("tool_completed", {"tool": name, "output": output})
            return output
        except BaseException as error:
            with self.db.session() as session:
                record = session.get(ToolExecution, execution_id)
                record.status = "cancelled" if isinstance(error, asyncio.CancelledError) else "failed"
                record.output = {"error": type(error).__name__}
            raise
