"""Runtime configuration, loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from ccm_common import constants


class Settings(BaseSettings):
    """Configuration shared by all services.

    Values are read from environment variables (and a local .env file when
    present). In Kubernetes the non-secret settings are injected by Helm; the
    agent retrieves the OpenAI key through the Dapr secret-store API.
    """

    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    # Service identity / networking.
    app_port: int = 8000
    log_level: str = "INFO"

    # Dapr sidecar endpoints (defaults match the Dapr sidecar conventions).
    dapr_http_port: int = 3500
    dapr_grpc_port: int = 50001

    # Dapr component names.
    pubsub_name: str = constants.PUBSUB_NAME
    statestore_name: str = constants.STATESTORE_NAME
    secretstore_name: str = constants.SECRETSTORE_NAME

    # App-ids for service invocation.
    agent_app_id: str = constants.APPID_AGENT
    case_service_app_id: str = constants.APPID_CASE_SERVICE
    intake_api_app_id: str = constants.APPID_INTAKE_API

    # Agent / OpenAI configuration.
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    # The environment value is an explicit local override. Kubernetes sets the
    # secret name/key and lets the agent retrieve the value through Dapr.
    openai_secret_name: str = "openai"
    openai_secret_key: str = "OPENAI_API_KEY"


@lru_cache
def get_settings() -> Settings:
    return Settings()
