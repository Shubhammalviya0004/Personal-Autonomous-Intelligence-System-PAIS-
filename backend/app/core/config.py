from pathlib import Path
from functools import lru_cache
import os
import secrets

from pydantic import SecretStr, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PAIS_", env_file=PROJECT_ROOT / ".env", extra="ignore")
    env: str = "development"
    database_url: str = "sqlite:///./storage/pais.db"
    storage_dir: Path = Path("storage")
    workspace_dir: Path = Path("workspace")
    jwt_secret: SecretStr = SecretStr("")
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:8080",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:8080",
    ]
    access_minutes: int = 30
    refresh_days: int = 14
    deepseek_api_key: SecretStr = SecretStr("")
    llm_base_url: str = "https://api.deepseek.com"
    flash_model: str = "deepseek-flash"
    pro_model: str = "deepseek-v4-pro"
    allow_pro: bool = False
    flash_input_price: float = Field(default=0.30, ge=0)
    flash_output_price: float = Field(default=1.20, ge=0)
    pro_input_price: float = Field(default=1.32, ge=0)
    pro_output_price: float = Field(default=3.96, ge=0)
    daily_budget_usd: float = Field(default=1.0, gt=0)
    monthly_budget_usd: float = Field(default=10.0, gt=0)
    task_token_budget: int = Field(default=12000, ge=64, le=200000)
    max_output_tokens: int = Field(default=2048, ge=64, le=8192)
    max_input_tokens: int = Field(default=16000, ge=128, le=32000)
    task_timeout_seconds: int = Field(default=180, ge=1, le=1800)
    max_agent_rounds: int = Field(default=6, ge=1, le=20)
    enable_semantic: bool = False
    embedding_model: str = "all-MiniLM-L6-v2"
    chroma_path: Path = Path("storage/chroma")
    neo4j_uri: str = ""
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr = SecretStr("")
    enable_scheduler: bool = True
    sandbox_image: str = "pais-sandbox:local"
    sandbox_timeout_seconds: int = Field(default=30, ge=1, le=120)
    research_contact: str = "local-development"
    openalex_api_key: SecretStr = SecretStr("")

    @model_validator(mode="after")
    def resolve_local_paths(self):
        for name in ("storage_dir", "workspace_dir", "chroma_path"):
            path = getattr(self, name)
            if not path.is_absolute():
                setattr(self, name, (PROJECT_ROOT / path).resolve())
        if self.database_url.startswith("sqlite:///"):
            database = self.database_url.removeprefix("sqlite:///")
            if database != ":memory:" and not Path(database).is_absolute():
                self.database_url = "sqlite:///" + (PROJECT_ROOT / database).resolve().as_posix()
        return self

    @model_validator(mode="after")
    def validate_environment(self):
        if self.env == "production" and (
            len(self.jwt_secret.get_secret_value()) < 32
            or self.jwt_secret.get_secret_value().startswith("replace-")
        ):
            raise ValueError("Production requires PAIS_JWT_SECRET with at least 32 characters")
        if self.env == "production" and not self.llm_base_url.startswith("https://"):
            raise ValueError("Production LLM endpoint must use HTTPS")
        return self

    def prepare(self):
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)
        if not self.jwt_secret.get_secret_value():
            path = self.storage_dir / ".jwt-secret"
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                pass
            else:
                with os.fdopen(fd, "w") as stream:
                    stream.write(secrets.token_urlsafe(48))
            self.jwt_secret = SecretStr(path.read_text().strip())
        if len(self.jwt_secret.get_secret_value()) < 32:
            raise ValueError("JWT secret must be at least 32 characters")


@lru_cache
def get_settings():
    return Settings()
