"""接口：页面用的平台接口，以及 Windows 执行器通过 HTTP 领任务、交结果的完整链路。"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from qima_hub.api.app import create_app
from qima_hub.core.runtime import Runtime
from qima_hub.core.worker import HttpTransport, InlineExecutor, Outbox, Worker


@pytest.fixture
def client(runtime: Runtime) -> Iterator[TestClient]:
    with TestClient(create_app(runtime, background=False)) as test_client:
        yield test_client


def test_健康检查和当前用户(client: TestClient) -> None:
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/me", headers={"X-Qima-User": "xiaowang"}).json()["user"] == "xiaowang"


def test_通过接口启动流程并查看详情(client: TestClient) -> None:
    response = client.post("/api/flows/simple/runs", json={"business_key": "K1", "input": {"value": "a"}})
    assert response.status_code == 200
    run_id = response.json()["run_id"]
    detail = client.get(f"/api/runs/{run_id}").json()
    assert detail["flow_title"] == "简单流程"
    assert detail["jobs"][0]["status"] == "queued"
    assert client.get("/api/runs", params={"q": "K1"}).json()["total"] == 1


def test_错误用中文返回(client: TestClient) -> None:
    response = client.post("/api/flows/disabled/runs", json={"business_key": "K"})
    assert response.status_code == 404
    assert "没有启用" in response.json()["error"]
    response = client.post("/api/flows/simple/runs", json={})
    assert response.status_code == 422
    assert response.json()["error"].startswith("参数不对")


def test_Windows执行器通过HTTP跑完整个流程(client: TestClient, runtime: Runtime) -> None:
    run_id = client.post(
        "/api/flows/publish/runs",
        json={"business_key": "V1", "input": {"video_code": "V1", "account": "TK01"}},
    ).json()["run_id"]
    transport = HttpTransport("http://testserver", "win-1", "token-1", ["windows"], "v", client=client)
    worker = Worker(
        transport,
        InlineExecutor(runtime.settings, resolve=runtime.registry.get),
        worker_id="win-1",
        concurrency=2,
        poll_seconds=0,
        outbox=Outbox(runtime.settings.outbox_dir),
    )
    for _ in range(5):
        worker.run_once()
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "succeeded"
    status = client.get("/api/status").json()
    assert [worker["id"] for worker in status["workers"]] == ["win-1"]


def test_执行器口令不对被拒绝(client: TestClient) -> None:
    response = client.post(
        "/api/worker/claim",
        json={"capabilities": ["windows"], "max_jobs": 1},
        headers={"Authorization": "Bearer wrong", "X-Worker-Id": "win-1"},
    )
    assert response.status_code == 401


def test_内部调用给等待中的流程发信号(client: TestClient) -> None:
    client.post("/api/flows/approval/runs", json={"business_key": "A1", "input": {"value": "v"}})
    headers = {"Authorization": "Bearer internal-1", "X-Caller": "feishu-bot"}
    body = {"flow_id": "approval", "business_key": "A1", "step": "approve", "outcome": "approved"}
    assert client.post("/api/internal/signal", json=body, headers=headers).status_code == 200
    assert (
        client.post("/api/internal/signal", json=body, headers={"Authorization": "Bearer x"}).status_code
        == 401
    )


def test_子Agent和告警列表(client: TestClient) -> None:
    agents = client.get("/api/agents").json()
    assert {item["name"] for item in agents["items"]} >= {"t_publish", "t_verify"}
    assert client.post("/api/alerts/test").status_code == 200
    assert client.get("/api/alerts").json()[0]["title"] == "测试告警"


def test_业务接口自动挂载(client: TestClient) -> None:
    response = client.get("/api/biz/trace", params={"q": "AB-1210-01-TK26"})
    assert response.status_code == 200
    assert response.json() == {"query": "AB-1210-01-TK26", "items": []}
