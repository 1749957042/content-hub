"""接口共用的依赖：拿运行时、认用户、认执行器、拿数据库会话。"""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from typing import cast
from urllib.parse import unquote

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from qima_hub.core.runtime import Runtime


def get_runtime(request: Request) -> Runtime:
    return cast(Runtime, request.app.state.runtime)


def current_user(request: Request, runtime: Runtime = Depends(get_runtime)) -> str:
    """当前登录的人。正式环境由 nginx + 工作台 qima.win 统一登录后带上 X-Qima-User 头。"""
    user = unquote(request.headers.get("X-Qima-User", "")).strip()
    if user:
        return user[:64]
    if runtime.settings.env != "prod" and runtime.settings.dev_user:
        return runtime.settings.dev_user
    raise HTTPException(status_code=401, detail="请先在工作台 qima.win 登录")


def worker_identity(request: Request, runtime: Runtime = Depends(get_runtime)) -> str:
    """执行器身份：X-Worker-Id + Authorization: Bearer 口令（QIMA_WORKER_TOKENS 里登记）。"""
    worker_id = request.headers.get("X-Worker-Id", "").strip()
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    expected = runtime.settings.worker_token_map().get(worker_id)
    if not worker_id or not expected or not hmac.compare_digest(expected, token):
        raise HTTPException(
            status_code=401, detail="执行器身份不对（检查 QIMA_WORKER_ID / QIMA_WORKER_TOKEN）"
        )
    return worker_id


def internal_identity(request: Request, runtime: Runtime = Depends(get_runtime)) -> str:
    """服务器内部程序（如飞书机器人）调用：Authorization: Bearer QIMA_INTERNAL_TOKEN。"""
    configured = runtime.settings.internal_token
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if configured is None or not hmac.compare_digest(configured.get_secret_value(), token):
        raise HTTPException(status_code=401, detail="内部口令不对")
    return request.headers.get("X-Caller", "internal")[:64]


def db_session(runtime: Runtime = Depends(get_runtime)) -> Iterator[Session]:
    """业务接口用的数据库会话：正常返回自动提交，出错自动回滚。"""
    with runtime.sessions.begin() as session:
        yield session
