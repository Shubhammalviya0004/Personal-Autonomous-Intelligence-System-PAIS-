from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(StrictModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def email_shape(cls, value):
        value = value.strip().lower()
        if "@" not in value or " " in value or "." not in value.split("@")[-1]:
            raise ValueError("A valid email is required")
        return value


class ConversationCreate(StrictModel):
    title: str = Field(default="New conversation", min_length=1, max_length=200)


class ChatRequest(StrictModel):
    conversation_id: str
    message: str = Field(min_length=1, max_length=20000)
    idempotency_key: str = Field(min_length=8, max_length=100)
    token_budget: int | None = Field(default=None, ge=64, le=200000)
    reasoning: bool = False


MemoryType = Literal["preference", "episodic", "semantic", "procedural", "reflective", "goal", "profile"]


class MemoryCreate(StrictModel):
    content: str = Field(min_length=1, max_length=4000)
    memory_type: MemoryType = "semantic"
    subject: str = Field(default="", max_length=120)
    scope: str = Field(default="global", min_length=1, max_length=160)
    importance: float = Field(default=0.5, ge=0, le=1)
    expiration_at: str | None = None


class MemoryPatch(StrictModel):
    content: str = Field(min_length=1, max_length=4000)


class SearchRequest(StrictModel):
    query: str = Field(min_length=1, max_length=1000)
    scope: str | None = Field(default=None, max_length=160)
    limit: int = Field(default=8, ge=1, le=30)


class ObjectiveRequest(StrictModel):
    objective: str = Field(min_length=3, max_length=12000)
    idempotency_key: str = Field(min_length=8, max_length=100)
    token_budget: int | None = Field(default=None, ge=64, le=200000)


class ProjectCreate(StrictModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)


class ScheduleCreate(StrictModel):
    objective: str = Field(min_length=3, max_length=2000)
    interval_minutes: int = Field(ge=15, le=525600)


class SettingsPatch(StrictModel):
    memory_enabled: bool


class TaskFeedback(StrictModel):
    success: bool
    lesson: str = Field(min_length=3, max_length=2000)
    proposed_change: str = Field(default="", max_length=4000)
