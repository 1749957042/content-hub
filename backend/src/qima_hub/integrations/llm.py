"""大模型（DeepSeek，兼容 OpenAI 接口）。子 Agent 通过 ctx.llm 使用，不要自己发请求。

规矩（沿用旧系统「机器人灵活识别」的做法）：
- 模型只负责理解和生成文字；要它做判断时用 structured()，按 Pydantic 模型返回、自动校验
- 拿到结果后必须对照真实数据核对（文件在不在、编号对不对），对不上就抛 NeedsHuman，不要硬做
- 绝不用模型生成的中文标题当发布文字（发布文字只用阿语「发布标题」）
"""

from __future__ import annotations

import json
import time
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from qima_hub.core.logs import get_logger
from qima_hub.sdk.errors import Fatal, Retryable
from qima_hub.settings import Settings

ModelT = TypeVar("ModelT", bound=BaseModel)
log = get_logger(__name__)


class DeepSeekLLM:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.deepseek.com",
        model: str = "deepseek-chat",
        timeout: float = 60.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.model = model
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.client = client or httpx.Client(timeout=timeout)
        self.headers = {"Authorization": f"Bearer {api_key}"}

    def _complete(self, messages: list[dict[str, str]], *, temperature: float, json_mode: bool) -> str:
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": temperature}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        started = time.monotonic()
        for attempt in (1, 2):
            try:
                response = self.client.post(self.url, json=body, headers=self.headers)
            except httpx.HTTPError as error:
                if attempt == 2:
                    raise Retryable(f"大模型接口连不上：{error}") from error
                time.sleep(2)
                continue
            if response.status_code in (429, 500, 502, 503, 504):
                if attempt == 2:
                    raise Retryable(f"大模型接口繁忙（HTTP {response.status_code}）")
                time.sleep(3)
                continue
            if response.status_code in (401, 403):
                raise Fatal("大模型密钥无效或没有权限（检查 QIMA_LLM_API_KEY）")
            if response.status_code != 200:
                raise Fatal(f"大模型接口返回 HTTP {response.status_code}：{response.text[:200]}")
            data = response.json()
            usage = data.get("usage") or {}
            log.info(
                "调用大模型",
                model=self.model,
                seconds=round(time.monotonic() - started, 1),
                prompt_tokens=usage.get("prompt_tokens"),
                completion_tokens=usage.get("completion_tokens"),
            )
            return str(data["choices"][0]["message"]["content"] or "")
        raise Retryable("大模型接口调用失败")  # pragma: no cover

    def chat(self, prompt: str, *, system: str = "", temperature: float = 0.3) -> str:
        messages = ([{"role": "system", "content": system}] if system else []) + [
            {"role": "user", "content": prompt}
        ]
        return self._complete(messages, temperature=temperature, json_mode=False)

    def structured(
        self,
        prompt: str,
        schema: type[ModelT],
        *,
        system: str = "",
        temperature: float = 0.0,
    ) -> ModelT:
        spec = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        guide = f"只输出一个 JSON 对象，不要任何解释。JSON 必须符合这个格式（JSON Schema）：\n{spec}"
        messages = [
            {"role": "system", "content": f"{system}\n\n{guide}".strip()},
            {"role": "user", "content": prompt},
        ]
        last_error = ""
        for _ in range(2):
            text = self._complete(messages, temperature=temperature, json_mode=True)
            try:
                return schema.model_validate_json(text)
            except ValidationError as error:
                last_error = str(error)[:500]
                messages += [
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": f"上面的 JSON 不符合格式：{last_error}\n请改正后重新只输出 JSON。",
                    },
                ]
        raise Retryable(f"大模型两次都没按格式返回：{last_error}")


def build_llm(settings: Settings) -> DeepSeekLLM:
    if settings.llm_api_key is None or not settings.llm_api_key.get_secret_value():
        raise Fatal("没有配置大模型密钥 QIMA_LLM_API_KEY")
    return DeepSeekLLM(
        settings.llm_api_key.get_secret_value(),
        base_url=settings.llm_base_url,
        model=settings.llm_model,
        timeout=settings.llm_timeout_seconds,
    )
