"""飞书开放平台（自建应用）的基础客户端：取令牌、发请求、翻页、限流重试。

这里只放「怎么调飞书」，不放业务（读哪张表、写哪一列由子 Agent 决定）。
旧系统的完整实现在 base/QIMA移交-内容工厂-1210/代码/qimaflow/data/feishu.py，迁移时按需搬过来，并补测试。
飞书表名、列名是和脚本工作流团队的约定，不能随便改（见 docs/business/interfaces.md）。

开发测试请用单独的飞书应用和多维表格副本（QIMA_FEISHU_APP_ID 指向测试应用），不要误写正式数据。
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import httpx

from qima_hub.core.logs import get_logger
from qima_hub.sdk.errors import Fatal, NeedsHuman, Retryable
from qima_hub.settings import Settings

BASE_URL = "https://open.feishu.cn/open-apis"
RATE_LIMIT_CODES = {99991400}
TOKEN_INVALID_CODES = {99991661, 99991663, 99991664, 99991668}
PERMISSION_CODES = {91403, 1254302, 99991672}
log = get_logger(__name__)


class FeishuClient:
    def __init__(
        self,
        app_id: str,
        app_secret: str,
        *,
        client: httpx.Client | None = None,
        base_url: str = BASE_URL,
        timeout: float = 30.0,
    ) -> None:
        self.app_id = app_id
        self.app_secret = app_secret
        self.base_url = base_url.rstrip("/")
        self.client = client or httpx.Client(timeout=timeout)
        self._token = ""
        self._token_expires = 0.0

    # ---------------------------------------------------------------- 令牌
    def tenant_token(self, *, refresh: bool = False) -> str:
        if self._token and not refresh and time.monotonic() < self._token_expires:
            return self._token
        try:
            response = self.client.post(
                f"{self.base_url}/auth/v3/tenant_access_token/internal",
                json={"app_id": self.app_id, "app_secret": self.app_secret},
            )
        except httpx.HTTPError as error:
            raise Retryable(f"连不上飞书：{error}") from error
        data = response.json()
        if data.get("code") != 0:
            raise Fatal(f"飞书应用凭证不对（检查 QIMA_FEISHU_APP_ID / SECRET）：{data.get('msg')}")
        self._token = str(data["tenant_access_token"])
        self._token_expires = time.monotonic() + int(data.get("expire", 7200)) - 300
        return self._token

    # ---------------------------------------------------------------- 请求
    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """返回飞书响应里的 data。出错按类型抛 Retryable / NeedsHuman / Fatal。"""
        refreshed = False
        for attempt in range(1, 4):
            headers = {"Authorization": f"Bearer {self.tenant_token(refresh=refreshed)}"}
            try:
                response = self.client.request(
                    method, f"{self.base_url}{path}", params=params, json=json, headers=headers
                )
            except httpx.HTTPError as error:
                if attempt == 3:
                    raise Retryable(f"连不上飞书：{error}") from error
                time.sleep(attempt)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 3:
                    raise Retryable(f"飞书繁忙（HTTP {response.status_code}）")
                time.sleep(2 * attempt)
                continue
            try:
                body = response.json()
            except ValueError as error:
                raise Retryable(f"飞书返回的不是 JSON（HTTP {response.status_code}）") from error
            code = body.get("code", 0)
            if code == 0:
                data: dict[str, Any] = body.get("data") or {}
                return data
            if code in TOKEN_INVALID_CODES and not refreshed:
                refreshed = True
                continue
            if code in RATE_LIMIT_CODES:
                if attempt == 3:
                    raise Retryable("飞书接口限流，稍后重试")
                time.sleep(2 * attempt)
                continue
            if code in PERMISSION_CODES:
                raise NeedsHuman(
                    f"飞书应用没有权限（code={code}）：{body.get('msg')}。请把应用加为文档协作者或开通权限"
                )
            raise Fatal(f"飞书接口出错（code={code}）：{body.get('msg')}")
        raise Retryable("飞书接口多次失败")  # pragma: no cover

    def paginate(
        self, path: str, params: dict[str, Any] | None = None, *, page_size: int = 500
    ) -> Iterator[dict[str, Any]]:
        page_token = ""
        while True:
            query = {**(params or {}), "page_size": page_size}
            if page_token:
                query["page_token"] = page_token
            data = self.request("GET", path, params=query)
            yield from data.get("items") or []
            if not data.get("has_more"):
                return
            page_token = str(data.get("page_token") or "")
            if not page_token:
                return

    # ---------------------------------------------------------------- 多维表格常用操作
    def list_records(self, app_token: str, table_id: str, **params: Any) -> list[dict[str, Any]]:
        return list(self.paginate(f"/bitable/v1/apps/{app_token}/tables/{table_id}/records", params))

    def batch_update_records(self, app_token: str, table_id: str, records: list[dict[str, Any]]) -> None:
        """records: [{"record_id": ..., "fields": {...}}]，每批最多 500 条。"""
        for start in range(0, len(records), 500):
            self.request(
                "POST",
                f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_update",
                json={"records": records[start : start + 500]},
            )

    def batch_create_records(
        self, app_token: str, table_id: str, fields_list: list[dict[str, Any]]
    ) -> list[str]:
        created: list[str] = []
        for start in range(0, len(fields_list), 500):
            data = self.request(
                "POST",
                f"/bitable/v1/apps/{app_token}/tables/{table_id}/records/batch_create",
                json={"records": [{"fields": fields} for fields in fields_list[start : start + 500]]},
            )
            created += [str(item.get("record_id")) for item in data.get("records") or []]
        return created


def build_feishu(settings: Settings) -> FeishuClient:
    if not settings.feishu_app_id or settings.feishu_app_secret is None:
        raise Fatal("没有配置飞书应用（QIMA_FEISHU_APP_ID、QIMA_FEISHU_APP_SECRET）")
    return FeishuClient(settings.feishu_app_id, settings.feishu_app_secret.get_secret_value())
