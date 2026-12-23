"""子 Agent 出问题时抛的错误。抛哪种错，主 Agent 就按哪种规则处理，子 Agent 自己不要写重试循环。

| 错误            | 什么时候用                               | 主 Agent 怎么处理                           |
| --------------- | ---------------------------------------- | ------------------------------------------- |
| Retryable       | 网络、下载、接口超时，确定没产生外部动作 | 按退避时间自动重试，次数用完算失败          |
| NotReady        | 条件还没满足（成片还没放进文件夹）       | 过一会儿再查，不算失败次数，等太久才算失败  |
| NeedsHuman      | 没登录、要验证码、账号被封               | 不重试，告警，等人在页面上点「重试」        |
| Uncertain       | 已经点了发布，但没确认结果               | 绝不重发；转到流程里的核实步骤，或者等人看  |
| PageChanged     | 页面上找不到按钮，多半是平台改版         | 会重试；同一步连续出现就暂停这个子 Agent    |
| Fatal           | 配置缺失、数据错误，重试也没用           | 不重试，告警                                |
| Cancelled       | 收到「停」                               | 停下，不算失败                              |

子 Agent 里出现没预料到的异常（代码 bug）时：没有外部动作的按 Retryable 处理；
`side_effects = "external"` 的按 Uncertain 处理，因为不知道发没发出去，宁可核实也不重发。
"""

from __future__ import annotations

from typing import Any, ClassVar


class AgentError(Exception):
    """所有子 Agent 错误的基类。不要直接抛它，用下面具体的几种。"""

    kind: ClassVar[str] = "fatal"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class Retryable(AgentError):
    """临时问题，并且确定没有产生外部动作，可以放心重试。"""

    kind = "retryable"


class NotReady(AgentError):
    """条件还没满足，过 retry_after_seconds 秒再来。不算失败次数。"""

    kind = "not_ready"

    def __init__(
        self,
        message: str,
        *,
        retry_after_seconds: int = 600,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message, details=details)
        self.retry_after_seconds = max(5, int(retry_after_seconds))


class NeedsHuman(AgentError):
    """需要人来处理：没登录、要验证码、要接受条款。程序绝不替人输入密码和验证码。"""

    kind = "needs_human"


class Uncertain(AgentError):
    """已经产生了外部动作（比如点了发布），但没能确认结果。主 Agent 不会重试，只会核实。"""

    kind = "uncertain"


class PageChanged(AgentError):
    """页面操作失败、确定没产生外部动作。page_step 写卡在哪一步（如「选封面」），用来判断要不要熔断。"""

    kind = "page_changed"

    def __init__(self, message: str, *, page_step: str = "", details: dict[str, Any] | None = None) -> None:
        merged = dict(details or {})
        if page_step:
            merged["page_step"] = page_step
        super().__init__(message, details=merged)
        self.page_step = page_step


class Fatal(AgentError):
    """重试也没用的错误：配置缺失、数据不对。"""

    kind = "fatal"


class Cancelled(AgentError):
    """收到了「停」，主动停下。"""

    kind = "cancelled"


ERROR_KINDS = {
    cls.kind for cls in (Retryable, NotReady, NeedsHuman, Uncertain, PageChanged, Fatal, Cancelled)
}
