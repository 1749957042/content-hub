"""业务接口（自由区）：一个文件一组接口，文件里定义 router = APIRouter(prefix="/xxx")，自动挂到 /api/biz/xxx。

不需要在任何地方登记。某个文件写坏了只会让它自己的接口不可用，并记录日志。
写法参考 trace.py，规范见 docs/standards/backend.md 的「业务接口」一节。
"""

from __future__ import annotations

import importlib
import pkgutil
import traceback
from collections.abc import Iterator

from fastapi import APIRouter

from qima_hub.core.logs import get_logger

log = get_logger(__name__)


def discover_routers(broken: dict[str, str] | None = None) -> Iterator[tuple[str, APIRouter]]:
    for module_info in sorted(pkgutil.iter_modules(__path__), key=lambda item: item.name):
        if module_info.name.startswith("_"):
            continue
        try:
            module = importlib.import_module(f"{__name__}.{module_info.name}")
        except Exception as error:  # noqa: BLE001 - 一个业务接口写坏了不能拖垮整个服务
            log.error("业务接口加载失败", module=module_info.name, error=str(error))
            if broken is not None:
                broken[module_info.name] = "".join(traceback.format_exception_only(error)).strip()
            continue
        router = getattr(module, "router", None)
        if isinstance(router, APIRouter):
            yield module_info.name, router
