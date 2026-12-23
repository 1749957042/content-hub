"""全局配置：从环境变量和 backend/.env 读取，配置项一律以 QIMA_ 开头。

冻结区：只有架构组修改。子 Agent 自己的配置在自己文件夹里定义（见 sdk.AgentSettings），不要往这里加。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="QIMA_",
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---------- 运行环境
    env: Literal["dev", "test", "prod"] = "dev"
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'var' / 'dev.db').as_posix()}"
    log_dir: Path = BACKEND_DIR / "var" / "logs"
    work_dir: Path = BACKEND_DIR / "var" / "work"
    outbox_dir: Path = BACKEND_DIR / "var" / "outbox"
    workflows_dir: Path = BACKEND_DIR / "workflows"
    log_level: str = "INFO"
    log_json: bool = False
    public_url: str = "http://localhost:5173"
    api_host: str = "127.0.0.1"
    api_port: int = 8000

    # ---------- 告警（飞书群自定义机器人）
    alert_feishu_webhook: SecretStr | None = None
    alert_feishu_secret: SecretStr | None = None
    alert_keyword: str = "QIMA"
    alert_repeat_minutes: int = 30
    alert_max_per_round: int = 5

    # ---------- 主 Agent
    lease_seconds: int = 120
    uncertain_grace_minutes: int = 15
    breaker_threshold: int = 2
    worker_offline_minutes: int = 3
    stuck_run_hours: int = 6

    # ---------- 执行器（worker）
    worker_id: str = "dev-local"
    worker_capabilities: str = "server"
    worker_concurrency: int = 2
    worker_poll_seconds: float = 5.0
    server_url: str = "http://127.0.0.1:8000"
    worker_token: SecretStr | None = None
    worker_tokens: SecretStr | None = None
    internal_token: SecretStr | None = None
    dev_user: str = "dev"

    # ---------- 大模型（DeepSeek，兼容 OpenAI 接口）
    llm_api_key: SecretStr | None = None
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-chat"
    llm_timeout_seconds: float = 60.0

    # ---------- 飞书开放平台（业务集成用，告警不需要）
    feishu_app_id: str | None = None
    feishu_app_secret: SecretStr | None = None

    @property
    def is_prod(self) -> bool:
        return self.env == "prod"

    def capabilities(self) -> list[str]:
        """这台机器能执行哪类子 Agent：server、windows。逗号分隔。"""
        return [item.strip() for item in self.worker_capabilities.split(",") if item.strip()]

    def worker_token_map(self) -> dict[str, str]:
        """服务器端：每台执行器的口令，格式 `win-office-1:口令,win-office-2:口令`。"""
        if self.worker_tokens is None:
            return {}
        pairs: dict[str, str] = {}
        for item in self.worker_tokens.get_secret_value().split(","):
            worker_id, _, token = item.strip().partition(":")
            if worker_id and token:
                pairs[worker_id.strip()] = token.strip()
        return pairs


@lru_cache
def get_settings() -> Settings:
    return Settings()
