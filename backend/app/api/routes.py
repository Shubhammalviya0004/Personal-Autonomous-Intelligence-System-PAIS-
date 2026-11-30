import asyncio
import json
from pathlib import Path
from fastapi import APIRouter, Depends, Request, HTTPException, Query, UploadFile, File
from fastapi.responses import StreamingResponse, FileResponse
from sqlalchemy import select, func

from app.core.security import current_user, owned, audit, digest, contains_secret, confined
from app.database.models import (
    Conversation,
    Message,
    Task,
    TaskEvent,
    Memory,
    MemoryVersion,
    Project,
    ResearchSession,
    ResearchPaper,
    Hypothesis,
    Experiment,
    ExperimentRun,
    ApprovalRequest,
    LLMUsage,
    KnowledgeEntity,
    Goal,
    ScheduledJob,
    Reflection,
    TaskStep,
    AgentRun,
    ToolExecution,
    SyncOutbox,
    now,
    uid,
)
from app.schemas.requests import (
    ConversationCreate,
    ChatRequest,
    MemoryCreate,
    MemoryPatch,
    SearchRequest,
    ObjectiveRequest,
    ProjectCreate,
    ScheduleCreate,
    TaskFeedback,
)
from app.memory.service import serialize
from app.orchestrator.manager import TERMINAL
from app.agents.catalog import public_agents

router = APIRouter(prefix="/api")


@router.post("/conversations", status_code=201, tags=["conversations"])
def create_conversation(body: ConversationCreate, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        record = Conversation(user_id=user.id, title=body.title)
        session.add(record)
        session.flush()
        return serialize(record)


@router.get("/conversations", tags=["conversations"])
def conversations(
    request: Request,
    q: str = Query(default="", max_length=200),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=30, ge=1, le=100),
    user=Depends(current_user),
):
    with request.app.state.db.session() as session:
        statement = select(Conversation).where(Conversation.user_id == user.id)
        if q:
            statement = statement.where(Conversation.title.icontains(q, autoescape=True))
        return [
            serialize(r)
            for r in session.scalars(
                statement.order_by(Conversation.updated_at.desc()).offset(offset).limit(limit)
            )
        ]


@router.get("/conversations/{identifier}", tags=["conversations"])
def conversation(
    identifier: str,
    request: Request,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    user=Depends(current_user),
):
    with request.app.state.db.session() as session:
        record = owned(session, Conversation, identifier, user.id)
        messages = session.scalars(
            select(Message)
            .where(Message.conversation_id == identifier, Message.user_id == user.id)
            .order_by(Message.created_at)
            .offset(offset)
            .limit(limit)
        ).all()
        return {**serialize(record), "messages": [serialize(m) for m in messages]}


@router.delete("/conversations/{identifier}", tags=["conversations"])
async def delete_conversation(
    identifier: str, request: Request, forget_memories: bool = False, user=Depends(current_user)
):
    with request.app.state.db.session() as session:
        owned(session, Conversation, identifier, user.id)
        tasks = session.scalars(
            select(Task.id).where(Task.conversation_id == identifier, Task.user_id == user.id)
        ).all()
    for task_id in tasks:
        await request.app.state.manager.cancel(task_id)
        await request.app.state.checkpointer.adelete_thread(task_id)
    if forget_memories:
        with request.app.state.db.session() as session:
            memories = session.scalars(
                select(Memory.id).where(Memory.user_id == user.id, Memory.source_id.in_(tasks))
            ).all()
        for memory_id in memories:
            request.app.state.memory.delete(user.id, memory_id)
    with request.app.state.db.session() as session:
        session.delete(owned(session, Conversation, identifier, user.id))
        audit(session, user.id, "conversation_deleted", identifier, memories_forgotten=forget_memories)
    return {"deleted": identifier}


async def event_stream(request, task_id, after=0):
    heartbeat = 0
    while True:
        if await request.is_disconnected():
            break
        with request.app.state.db.session() as session:
            events = session.scalars(
                select(TaskEvent)
                .where(TaskEvent.task_id == task_id, TaskEvent.sequence > after)
                .order_by(TaskEvent.sequence)
                .limit(100)
            ).all()
            task = session.get(Task, task_id)
            status = task.status if task else "cancelled"
        for event in events:
            after = event.sequence
            yield f"id: {after}\nevent: {event.event}\ndata: {json.dumps(event.data)}\n\n"
        if not events and (status in TERMINAL or status == "awaiting_approval"):
            break
        heartbeat += 1
        if heartbeat % 60 == 0:
            yield ": heartbeat\n\n"
        await asyncio.sleep(0.15)


def stream_response(request, task_id, after=0):
    return StreamingResponse(
        event_stream(request, task_id, after),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "X-Task-ID": task_id},
    )


@router.post("/chat/stream", tags=["conversations"])
async def chat(body: ChatRequest, request: Request, user=Depends(current_user)):
    if body.reasoning and not request.app.state.settings.allow_pro:
        raise HTTPException(403, "Pro reasoning is disabled")
    task, _ = request.app.state.manager.create(
        user.id,
        body.message,
        body.idempotency_key,
        conversation_id=body.conversation_id,
        token_budget=body.token_budget,
    )
    await request.app.state.manager.launch(task.id, reasoning=body.reasoning)
    return stream_response(request, task.id)


@router.get("/tasks", tags=["tasks"])
def tasks(request: Request, limit: int = Query(default=50, ge=1, le=200), user=Depends(current_user)):
    with request.app.state.db.session() as session:
        return [
            serialize(r)
            for r in session.scalars(
                select(Task).where(Task.user_id == user.id).order_by(Task.created_at.desc()).limit(limit)
            )
        ]


@router.get("/tasks/{identifier}", tags=["tasks"])
def task(identifier: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        record = owned(session, Task, identifier, user.id)
        steps = session.scalars(
            select(TaskStep).where(TaskStep.task_id == identifier, TaskStep.user_id == user.id)
        ).all()
        runs = session.scalars(
            select(AgentRun).where(AgentRun.task_id == identifier, AgentRun.user_id == user.id)
        ).all()
        tools = session.scalars(
            select(ToolExecution).where(ToolExecution.task_id == identifier, ToolExecution.user_id == user.id)
        ).all()
        return {
            **serialize(record),
            "steps": [serialize(r) for r in steps],
            "agent_runs": [serialize(r) for r in runs],
            "tool_executions": [serialize(r) for r in tools],
        }


@router.post("/tasks/{identifier}/cancel", tags=["tasks"])
async def cancel(identifier: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        owned(session, Task, identifier, user.id)
    await request.app.state.manager.cancel(identifier)
    with request.app.state.db.session() as session:
        return {"status": owned(session, Task, identifier, user.id).status}


@router.post("/tasks/{identifier}/feedback", tags=["tasks"])
def task_feedback(identifier: str, body: TaskFeedback, request: Request, user=Depends(current_user)):
    if contains_secret(body.lesson) or contains_secret(body.proposed_change):
        raise HTTPException(400, "Feedback contains possible secrets")
    with request.app.state.db.session() as session:
        record = owned(session, Task, identifier, user.id)
        if record.status not in TERMINAL:
            raise HTTPException(409, "Complete or cancel the task before providing outcome feedback")
        reflection = Reflection(
            user_id=user.id,
            task_id=identifier,
            lesson=body.lesson,
            verified=True,
            proposed_change=body.proposed_change,
        )
        session.add(reflection)
        session.flush()
        reflection_id = reflection.id
        audit(
            session, user.id, "task_feedback", identifier, success=body.success, reflection_id=reflection_id
        )
    memory = request.app.state.memory.create(
        user.id,
        f"User-reported {'successful' if body.success else 'unsuccessful'} task outcome: {body.lesson}",
        memory_type="reflective",
        source_id=reflection_id,
        source_type="user_feedback",
        importance=0.8,
    )
    return {"reflection_id": reflection_id, "memory": memory, "system_changes_applied": False}


@router.get("/tasks/{identifier}/events", tags=["tasks"])
def task_events(
    identifier: str, request: Request, after: int = Query(default=0, ge=0), user=Depends(current_user)
):
    with request.app.state.db.session() as session:
        owned(session, Task, identifier, user.id)
    try:
        after = max(after, int(request.headers.get("last-event-id", "0")))
    except ValueError:
        raise HTTPException(400, "Invalid event cursor") from None
    return stream_response(request, identifier, after)


@router.get("/agents", tags=["tasks"])
def agents(user=Depends(current_user)):
    return public_agents()


@router.get("/memories", tags=["memory"])
def memories(
    request: Request,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user=Depends(current_user),
):
    with request.app.state.db.session() as session:
        return [
            serialize(r)
            for r in session.scalars(
                select(Memory)
                .where(Memory.user_id == user.id)
                .order_by(Memory.updated_at.desc())
                .offset(offset)
                .limit(limit)
            )
        ]


@router.post("/memories", status_code=201, tags=["memory"])
def create_memory(body: MemoryCreate, request: Request, user=Depends(current_user)):
    return request.app.state.memory.create(user.id, **body.model_dump())


@router.post("/memories/search", tags=["memory"])
async def search_memories(body: SearchRequest, request: Request, user=Depends(current_user)):
    return await asyncio.to_thread(
        request.app.state.memory.search, user.id, body.query, body.scope, body.limit
    )


@router.patch("/memories/{identifier}", tags=["memory"])
def update_memory(identifier: str, body: MemoryPatch, request: Request, user=Depends(current_user)):
    return request.app.state.memory.correct(user.id, identifier, body.content)


@router.post("/memories/{identifier}/confirm", tags=["memory"])
def confirm_memory(identifier: str, request: Request, user=Depends(current_user)):
    return request.app.state.memory.confirm(user.id, identifier)


@router.get("/memories/{identifier}/versions", tags=["memory"])
def memory_versions(identifier: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        owned(session, Memory, identifier, user.id)
        return [
            serialize(r)
            for r in session.scalars(
                select(MemoryVersion).where(
                    MemoryVersion.memory_id == identifier, MemoryVersion.user_id == user.id
                )
            )
        ]


@router.delete("/memories/{identifier}", tags=["memory"])
def delete_memory(identifier: str, request: Request, user=Depends(current_user)):
    request.app.state.memory.delete(user.id, identifier)
    return {"deleted": identifier}


@router.get("/twin", tags=["memory"])
def twin(request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        return {
            "entities": [
                serialize(r)
                for r in session.scalars(
                    select(KnowledgeEntity).where(KnowledgeEntity.user_id == user.id).limit(200)
                )
            ],
            "goals": [
                serialize(r) for r in session.scalars(select(Goal).where(Goal.user_id == user.id).limit(100))
            ],
            "memory_enabled": user.memory_enabled,
        }


@router.post("/memories/reconcile", tags=["memory"])
def reconcile(request: Request, user=Depends(current_user)):
    request.app.state.derived.rebuild(user.id)
    return {"status": "queued"}


@router.post("/research", status_code=202, tags=["research"])
async def research(body: ObjectiveRequest, request: Request, user=Depends(current_user)):
    record, _ = request.app.state.manager.create(user.id, **body.model_dump(), kind="research")
    await request.app.state.manager.launch(record.id)
    return {"task_id": record.id}


@router.get("/research", tags=["research"])
def research_list(request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        return [
            serialize(r)
            for r in session.scalars(
                select(ResearchSession)
                .where(ResearchSession.user_id == user.id)
                .order_by(ResearchSession.created_at.desc())
                .limit(100)
            )
        ]


@router.get("/research/{identifier}", tags=["research"])
def research_detail(identifier: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        record = owned(session, ResearchSession, identifier, user.id)
        hypotheses = session.scalars(
            select(Hypothesis).where(Hypothesis.session_id == identifier, Hypothesis.user_id == user.id)
        ).all()
        return {**serialize(record), "hypotheses": [serialize(r) for r in hypotheses]}


@router.get("/research/{identifier}/papers", tags=["research"])
def papers(identifier: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        owned(session, ResearchSession, identifier, user.id)
        return [
            serialize(r)
            for r in session.scalars(
                select(ResearchPaper).where(
                    ResearchPaper.session_id == identifier, ResearchPaper.user_id == user.id
                )
            )
        ]


@router.get("/research/{identifier}/experiments", tags=["research"])
def research_experiments(identifier: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        research = owned(session, ResearchSession, identifier, user.id)
        return [
            serialize(r)
            for r in session.scalars(
                select(Experiment).where(
                    Experiment.user_id == user.id, Experiment.task_id == research.task_id
                )
            )
        ]


@router.get("/research/{identifier}/report", tags=["research"])
def research_report(identifier: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        return {"report": owned(session, ResearchSession, identifier, user.id).report}


@router.get("/experiments", tags=["experiments"])
def experiments(request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        records = session.scalars(
            select(Experiment)
            .where(Experiment.user_id == user.id)
            .order_by(Experiment.created_at.desc())
            .limit(50)
        ).all()
        return [
            {
                **serialize(r),
                "runs": [
                    serialize(x)
                    for x in session.scalars(
                        select(ExperimentRun).where(
                            ExperimentRun.experiment_id == r.id, ExperimentRun.user_id == user.id
                        )
                    )
                ],
            }
            for r in records
        ]


@router.get("/experiments/runs/{identifier}/artifacts/{name:path}", tags=["experiments"])
def artifact(identifier: str, name: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        record = owned(session, ExperimentRun, identifier, user.id)
        if name not in {a["name"] for a in record.artifacts}:
            raise HTTPException(404, "Artifact not found")
    root = request.app.state.settings.storage_dir / "artifacts" / user.id / identifier
    path = confined(root, name)
    if not path.is_file():
        raise HTTPException(404, "Artifact unavailable")
    return FileResponse(path, filename=Path(name).name)


@router.post("/projects", status_code=201, tags=["projects"])
def create_project(body: ProjectCreate, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        record = Project(user_id=user.id, **body.model_dump())
        session.add(record)
        session.flush()
        return serialize(record)


@router.get("/projects", tags=["projects"])
def projects(request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        return [
            serialize(r)
            for r in session.scalars(select(Project).where(Project.user_id == user.id).limit(100))
        ]


@router.get("/projects/{identifier}", tags=["projects"])
def project(identifier: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        record = serialize(owned(session, Project, identifier, user.id))
    return {
        **record,
        "files": request.app.state.workspace.list_files(user.id, identifier),
        "changes": request.app.state.workspace.diff(user.id, identifier),
    }


@router.get("/projects/{identifier}/file", tags=["projects"])
def project_file(identifier: str, path: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        owned(session, Project, identifier, user.id)
    content = request.app.state.workspace.read(user.id, identifier, path)
    return {"content": content, "sha256": digest(content)}


@router.post("/projects/{identifier}/tasks", status_code=202, tags=["projects"])
async def project_task(identifier: str, body: ObjectiveRequest, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        owned(session, Project, identifier, user.id)
    record, _ = request.app.state.manager.create(
        user.id, **body.model_dump(), kind="development", project_id=identifier
    )
    await request.app.state.manager.launch(record.id)
    return {"task_id": record.id}


@router.get("/approvals", tags=["approvals"])
def approvals(request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        return [
            serialize(r)
            for r in session.scalars(
                select(ApprovalRequest)
                .where(ApprovalRequest.user_id == user.id)
                .order_by(ApprovalRequest.created_at.desc())
                .limit(100)
            )
        ]


async def decide(identifier, decision, request, user):
    with request.app.state.db.session() as session:
        approval = owned(session, ApprovalRequest, identifier, user.id)
        task = owned(session, Task, approval.task_id, user.id)
        if task.status in TERMINAL or approval.expires_at < now():
            raise HTTPException(409, "Approval is expired or task is no longer active")
        if approval.status != "pending":
            raise HTTPException(409, "Approval was already decided")
        if task.status != "awaiting_approval":
            raise HTTPException(409, "Task has not reached its approval checkpoint; retry shortly")
        approval.status, approval.decided_at = decision, now()
        audit(session, user.id, "approval_" + decision, identifier, arguments_hash=approval.arguments_hash)
        task_id = approval.task_id
    await request.app.state.manager.launch(task_id, resume=True)
    return {"status": decision, "task_id": task_id}


@router.post("/approvals/{identifier}/approve", tags=["approvals"])
async def approve(identifier: str, request: Request, user=Depends(current_user)):
    return await decide(identifier, "approved", request, user)


@router.post("/approvals/{identifier}/reject", tags=["approvals"])
async def reject(identifier: str, request: Request, user=Depends(current_user)):
    return await decide(identifier, "rejected", request, user)


@router.get("/usage", tags=["monitoring"])
def usage(request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        records = session.scalars(
            select(LLMUsage)
            .where(LLMUsage.user_id == user.id)
            .order_by(LLMUsage.created_at.desc())
            .limit(200)
        ).all()
        return {
            "requests": [serialize(r) for r in records],
            "cost_type": "estimated_usd_at_configured_rates",
            "estimated_cost": sum(r.estimated_cost for r in records),
            "provider_reported_tokens": sum(
                r.input_tokens + r.output_tokens for r in records if r.provider_usage_reported
            ),
            "daily_limit_usd": request.app.state.settings.daily_budget_usd,
            "monthly_limit_usd": request.app.state.settings.monthly_budget_usd,
        }


@router.get("/system/health", tags=["monitoring"])
def health(request: Request, user=Depends(current_user)):
    cfg = request.app.state.settings
    return {
        "status": "ok",
        "llm_configured": bool(cfg.deepseek_api_key.get_secret_value()),
        "semantic_enabled": cfg.enable_semantic,
        "graph_configured": bool(cfg.neo4j_uri),
        "scheduler_enabled": cfg.enable_scheduler,
    }


@router.get("/system/metrics", tags=["monitoring"])
def metrics(request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        return {
            "task_counts": dict(
                session.execute(
                    select(Task.status, func.count()).where(Task.user_id == user.id).group_by(Task.status)
                ).all()
            ),
            "pending_memory_sync": session.scalar(
                select(func.count())
                .select_from(SyncOutbox)
                .where(SyncOutbox.user_id == user.id, SyncOutbox.status == "pending")
            ),
        }


@router.get("/settings", tags=["settings"])
def settings(request: Request, user=Depends(current_user)):
    cfg = request.app.state.settings
    return {
        "flash_model": cfg.flash_model,
        "pro_model": cfg.pro_model,
        "allow_pro": cfg.allow_pro,
        "task_token_budget": cfg.task_token_budget,
        "max_agent_rounds": cfg.max_agent_rounds,
        "daily_budget_usd": cfg.daily_budget_usd,
        "monthly_budget_usd": cfg.monthly_budget_usd,
        "memory_enabled": user.memory_enabled,
        "semantic_enabled": cfg.enable_semantic,
        "graph_configured": bool(cfg.neo4j_uri),
        "provider_configured": bool(cfg.deepseek_api_key.get_secret_value()),
        "execution_policy": "Human approval for file writes, code execution and recurring jobs",
    }


@router.get("/schedules", tags=["scheduling"])
def schedules(request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        return [
            serialize(r) for r in session.scalars(select(ScheduledJob).where(ScheduledJob.user_id == user.id))
        ]


@router.post("/schedules", status_code=201, tags=["scheduling"])
def create_schedule(body: ScheduleCreate, request: Request, user=Depends(current_user)):
    from datetime import datetime, timedelta, timezone

    with request.app.state.db.session() as session:
        record = ScheduledJob(
            user_id=user.id,
            **body.model_dump(),
            next_run_at=(datetime.now(timezone.utc) + timedelta(minutes=body.interval_minutes)).isoformat(),
        )
        session.add(record)
        session.flush()
        audit(session, user.id, "schedule_created", record.id)
        return serialize(record)


@router.delete("/schedules/{identifier}", tags=["scheduling"])
def delete_schedule(identifier: str, request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        session.delete(owned(session, ScheduledJob, identifier, user.id))
        audit(session, user.id, "schedule_deleted", identifier)
    return {"deleted": identifier}


@router.get("/reflections", tags=["memory"])
def reflections(request: Request, user=Depends(current_user)):
    with request.app.state.db.session() as session:
        return [
            serialize(r)
            for r in session.scalars(select(Reflection).where(Reflection.user_id == user.id).limit(100))
        ]


@router.post("/uploads", status_code=201, tags=["memory"])
async def upload(request: Request, file: UploadFile = File(...), user=Depends(current_user)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".txt", ".md", ".csv", ".py", ".pdf"}:
        raise HTTPException(415, "Only text, Markdown, CSV, Python and PDF uploads are enabled")
    data = await file.read(200001)
    await file.close()
    if len(data) > 200000:
        raise HTTPException(413, "Upload exceeds 200 KB limit")
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise HTTPException(415, "Invalid PDF signature")
        # The parser is a fixed program; hostile PDF bytes never enter a native host parser.
        parser = """import pymupdf as fitz,json
document=fitz.open('document.pdf')
if document.needs_pass or len(document)>100: raise ValueError('Encrypted PDF or page limit exceeded')
pages=[]
remaining=10000
for i,page in enumerate(document):
    text=page.get_text()[:min(2000,remaining)]
    remaining-=len(text)
    if text.strip(): pages.append({'page':i+1,'text':text})
    if remaining<=0: break
print(json.dumps({'pages':pages,'page_count':len(document),'truncated':remaining<=0},ensure_ascii=False))
"""
        try:
            result = await request.app.state.sandbox.run(
                "pdf-" + uid(), {"main.py": parser, "document.pdf": data}
            )
        except Exception:
            raise HTTPException(503, "PDF extraction requires Docker and the pais-sandbox image") from None
        if result.status != "completed":
            raise HTTPException(422, "PDF could not be parsed within sandbox limits")
        parsed = json.loads(result.stdout)
        text = "\n\n".join(f"Page {p['page']}: {p['text']}" for p in parsed["pages"])
    else:
        if b"\x00" in data:
            raise HTTPException(415, "Text upload contains binary data")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(415, "Upload must be UTF-8 text") from None
    if contains_secret(text):
        raise HTTPException(400, "Upload contains possible secrets")
    source = "upload:" + uid()
    memories = []
    for start in range(0, len(text), 3000):
        chunk = text[start : start + 3200].strip()
        if chunk:
            memories.append(
                request.app.state.memory.create(
                    user.id,
                    chunk,
                    source_id=source,
                    source_type="document",
                    verification="pending_confirmation",
                    confidence=0.5,
                )
            )
    return {"source_id": source, "chunks": len(memories), "status": "review_memories_before_retrieval"}
