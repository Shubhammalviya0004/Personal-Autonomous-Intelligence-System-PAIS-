"""SQLite/PostgreSQL portable authoritative records. Derived stores contain only references."""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import String, Text, Integer, Float, Boolean, ForeignKey, UniqueConstraint, JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def uid():
    return str(uuid4())


def now():
    return datetime.now(timezone.utc).isoformat()


class Base(DeclarativeBase):
    pass


class Identity:
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    created_at: Mapped[str] = mapped_column(String(40), default=now, index=True)


class Owned(Identity):
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)


class User(Identity, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(20), default="user")
    memory_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class RefreshToken(Owned, Base):
    __tablename__ = "refresh_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[str] = mapped_column(String(40))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)


class Conversation(Owned, Base):
    __tablename__ = "conversations"
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    summary: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[str] = mapped_column(String(40), default=now, index=True)


class Message(Owned, Base):
    __tablename__ = "messages"
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class Memory(Owned, Base):
    __tablename__ = "memories"
    __table_args__ = (UniqueConstraint("user_id", "fingerprint"),)
    memory_type: Mapped[str] = mapped_column(String(30), index=True)
    content: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(String(120), default="")
    scope: Mapped[str] = mapped_column(String(160), default="global", index=True)
    source_id: Mapped[str] = mapped_column(String(100))
    source_type: Mapped[str] = mapped_column(String(30))
    confidence: Mapped[float] = mapped_column(Float, default=1)
    importance: Mapped[float] = mapped_column(Float, default=0.5)
    fingerprint: Mapped[str] = mapped_column(String(64))
    verification_status: Mapped[str] = mapped_column(String(30), default="user_confirmed")
    sensitivity_level: Mapped[str] = mapped_column(String(20), default="normal")
    expiration_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40), default=now)
    last_accessed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    access_count: Mapped[int] = mapped_column(Integer, default=0)


class MemoryVersion(Owned, Base):
    __tablename__ = "memory_versions"
    memory_id: Mapped[str] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), index=True)
    content: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(String(120))


class Project(Owned, Base):
    __tablename__ = "projects"
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")


class Goal(Owned, Base):
    __tablename__ = "goals"
    objective: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="active")


class Task(Owned, Base):
    __tablename__ = "tasks"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key"),)
    conversation_id: Mapped[str | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=True, index=True
    )
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), nullable=True
    )
    objective: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30), default="chat")
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    token_budget: Mapped[int] = mapped_column(Integer)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    time_limit: Mapped[int] = mapped_column(Integer, default=180)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    result: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class TaskStep(Owned, Base):
    __tablename__ = "task_steps"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    objective: Mapped[str] = mapped_column(Text)
    agent: Mapped[str] = mapped_column(String(40))
    dependencies: Mapped[list] = mapped_column(JSON, default=list)
    tools: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    success_criteria: Mapped[str] = mapped_column(Text)
    retry_limit: Mapped[int] = mapped_column(Integer, default=1)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    token_budget: Mapped[int] = mapped_column(Integer, default=2000)
    time_limit: Mapped[int] = mapped_column(Integer, default=60)
    approval_required: Mapped[bool] = mapped_column(Boolean, default=False)
    output: Mapped[str] = mapped_column(Text, default="")


class TaskEvent(Owned, Base):
    __tablename__ = "task_events"
    sequence: Mapped[int] = mapped_column(Integer, index=True)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(40))
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class AgentRun(Owned, Base):
    __tablename__ = "agent_runs"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    agent: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default="running")
    output: Mapped[str] = mapped_column(Text, default="")
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


class ToolExecution(Owned, Base):
    __tablename__ = "tool_executions"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    tool: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(30))
    input_hash: Mapped[str] = mapped_column(String(64))
    output: Mapped[dict] = mapped_column(JSON, default=dict)


class ResearchSession(Owned, Base):
    __tablename__ = "research_sessions"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    objective: Mapped[str] = mapped_column(Text)
    report: Mapped[str] = mapped_column(Text, default="")


class ResearchPaper(Owned, Base):
    __tablename__ = "research_papers"
    session_id: Mapped[str] = mapped_column(
        ForeignKey("research_sessions.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(40))
    identifier: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(Text)
    abstract: Mapped[str] = mapped_column(Text, default="")
    authors: Mapped[list] = mapped_column(JSON, default=list)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    retrieved_at: Mapped[str] = mapped_column(String(40), default=now)


class Citation(Owned, Base):
    __tablename__ = "citations"
    session_id: Mapped[str] = mapped_column(
        ForeignKey("research_sessions.id", ondelete="CASCADE"), index=True
    )
    paper_id: Mapped[str] = mapped_column(ForeignKey("research_papers.id", ondelete="CASCADE"))
    label: Mapped[str] = mapped_column(String(30))
    evidence: Mapped[str] = mapped_column(Text)


class Hypothesis(Owned, Base):
    __tablename__ = "hypotheses"
    session_id: Mapped[str] = mapped_column(
        ForeignKey("research_sessions.id", ondelete="CASCADE"), index=True
    )
    statement: Mapped[str] = mapped_column(Text)
    metric: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text)
    assumptions: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(30), default="untested")


class Experiment(Owned, Base):
    __tablename__ = "experiments"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str | None] = mapped_column(
        ForeignKey("research_sessions.id", ondelete="CASCADE"), nullable=True
    )
    code: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    seed: Mapped[int] = mapped_column(Integer, default=42)


class ExperimentRun(Owned, Base):
    __tablename__ = "experiment_runs"
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(30))
    stdout: Mapped[str] = mapped_column(Text, default="")
    stderr: Mapped[str] = mapped_column(Text, default="")
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    artifacts: Mapped[list] = mapped_column(JSON, default=list)


class ExperimentResult(Owned, Base):
    __tablename__ = "experiment_results"
    run_id: Mapped[str] = mapped_column(ForeignKey("experiment_runs.id", ondelete="CASCADE"), index=True)
    data: Mapped[dict] = mapped_column(JSON)


class Reflection(Owned, Base):
    __tablename__ = "reflections"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    lesson: Mapped[str] = mapped_column(Text)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    proposed_change: Mapped[str] = mapped_column(Text, default="")


class KnowledgeEntity(Owned, Base):
    __tablename__ = "knowledge_entities"
    memory_id: Mapped[str] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    relation: Mapped[str] = mapped_column(String(40))


class ApprovalRequest(Owned, Base):
    __tablename__ = "approval_requests"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    tool: Mapped[str] = mapped_column(String(80))
    arguments: Mapped[dict] = mapped_column(JSON)
    arguments_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    expires_at: Mapped[str] = mapped_column(String(40))
    decided_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    used_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class ScheduledJob(Owned, Base):
    __tablename__ = "scheduled_jobs"
    objective: Mapped[str] = mapped_column(Text)
    interval_minutes: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    next_run_at: Mapped[str] = mapped_column(String(40), index=True)


class LLMUsage(Owned, Base):
    __tablename__ = "llm_usage"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    reserved_tokens: Mapped[int] = mapped_column(Integer)
    estimated_cost: Mapped[float] = mapped_column(Float)
    provider_usage_reported: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(30), default="reserved")


class AuditLog(Owned, Base):
    __tablename__ = "audit_logs"
    action: Mapped[str] = mapped_column(String(100))
    resource_id: Mapped[str] = mapped_column(String(100), default="")
    details: Mapped[dict] = mapped_column(JSON, default=dict)


class SyncOutbox(Owned, Base):
    __tablename__ = "sync_outbox"
    memory_id: Mapped[str] = mapped_column(String(36), index=True)
    operation: Mapped[str] = mapped_column(String(20))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    last_error: Mapped[str] = mapped_column(String(200), default="")


class UserProfile(Owned, Base):
    __tablename__ = "user_profiles"
    display_name: Mapped[str] = mapped_column(String(160), default="")
    information: Mapped[dict] = mapped_column(JSON, default=dict)


class Preference(Owned, Base):
    __tablename__ = "preferences"
    memory_id: Mapped[str] = mapped_column(ForeignKey("memories.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(120))
    scope: Mapped[str] = mapped_column(String(160), default="global")


class DevelopmentChange(Owned, Base):
    __tablename__ = "development_changes"
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(String(500))
    before_hash: Mapped[str] = mapped_column(String(64))
    before_content: Mapped[str] = mapped_column(Text)
    after_content: Mapped[str] = mapped_column(Text)
    diff: Mapped[str] = mapped_column(Text)
