"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ORDERS_", extra="ignore")

    database_url: str | None = None          # None: in-memory store (tests, local demo)
    model_provider: str = "offline"          # "offline" or "bedrock" (AgentCore model call)
    bedrock_model_id: str = "anthropic.claude-3-5-haiku-20241022-v1:0"
    aws_region: str = "us-east-1"
    session_ttl_minutes: int = 30            # PRD FR2: session memory is kept for 30 minutes
    memory_turns: int = 4                    # how many recent turns the agent re-reads
    cost_per_model_call_usd: float = 0.0004  # illustrative unit prices for the cost report
    cost_per_tool_call_usd: float = 0.00002
    cost_per_runtime_second_usd: float = 0.0000833
    max_steps: int = 3                       # bounded loop: at most this many tool calls per turn


@lru_cache
def get_settings() -> Settings:
    return Settings()
