"""子 Agent 通过 ctx 拿到的外部服务接口。具体实现在 integrations/，测试时用 sdk.testing 里的假实现。"""

from __future__ import annotations

from typing import Protocol, TypeVar

from pydantic import BaseModel

ModelT = TypeVar("ModelT", bound=BaseModel)


class LLM(Protocol):
    """大模型。规矩：模型只负责「理解和生成文字」，不直接决定发哪个文件、改哪条记录。

    需要模型做判断时用 structured()：给一个 Pydantic 模型当格式，返回的结果已经校验过；
    拿到结果后，还要再对照真实数据核对一遍，对不上就抛 NeedsHuman，不要硬做。
    """

    def chat(self, prompt: str, *, system: str = "", temperature: float = 0.3) -> str: ...

    def structured(
        self,
        prompt: str,
        schema: type[ModelT],
        *,
        system: str = "",
        temperature: float = 0.0,
    ) -> ModelT: ...
