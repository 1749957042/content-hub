"""子 Agent 自己的配置，放在自己的文件夹里，不用改全局配置文件（避免多人同时改一个文件起冲突）。

写法：
    class Settings(AgentSettings):
        model_config = agent_settings_config("tiktok_publisher")
        upload_timeout_seconds: int = 600

对应 backend/.env 里的 QIMA_TIKTOK_PUBLISHER_UPLOAD_TIMEOUT_SECONDS=900。
新增的配置项要同时写进 backend/.env.example，并写清楚含义。
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict

from qima_hub.settings import ENV_FILE


def agent_settings_config(agent_name: str) -> SettingsConfigDict:
    return SettingsConfigDict(
        env_prefix=f"QIMA_{agent_name.upper()}_",
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )


class AgentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")
