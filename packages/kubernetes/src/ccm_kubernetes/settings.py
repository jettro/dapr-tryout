"""Settings for the tutorial only; the original Dapr configuration is unchanged."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="K8S_", extra="ignore")

    port: int = Field(default=8000, ge=1, le=65535)
    case_service_url: str = "http://cases:8000"
    triage_url: str = "http://triage:8000"
    redis_url: str = "redis://redis:6379/0"
    redis_key: str = "kubernetes-tutorial:cases"
    triage_timeout_seconds: float = Field(default=8, gt=0, le=120)
    frontend_timeout_seconds: float = Field(default=12, gt=0, le=180)
    startup_delay_seconds: float = Field(default=0, ge=0, le=60)
    triage_delay_seconds: float = Field(default=0, ge=0, le=60)
    triage_fail: bool = False
    triage_cpu_iterations: int = Field(default=0, ge=0, le=1_000_000)
    triage_memory_mib: int = Field(default=0, ge=0, le=256)
    close_connections: bool = False
    enable_lab_controls: bool = False
    build_label: str = Field(
        default="local", min_length=1, max_length=60, pattern=r"^[A-Za-z0-9._-]+$",
    )
