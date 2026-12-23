"""真实并发：多个执行器同时在 PostgreSQL 上抢任务。只在设置了 QIMA_TEST_DATABASE_URL 时跑（CI 会跑）。"""

from __future__ import annotations

import threading
import time

import pytest

from qima_hub.core.runtime import Runtime


@pytest.mark.postgres
def test_多个执行器同时领任务_不重复领_同一账号不会同时被操作(runtime: Runtime) -> None:
    if runtime.db_engine.dialect.name != "postgresql":
        pytest.skip("需要真实 PostgreSQL：设置 QIMA_TEST_DATABASE_URL")
    accounts = ["TK01", "TK02", "TK03"]
    for index in range(12):
        code = f"C{index}"
        runtime.engine.start_run("publish", code, {"video_code": code, "account": accounts[index % 3]})

    claimed: list[str] = []
    holders: dict[str, str] = {}
    violations: list[str] = []
    guard = threading.Lock()

    def work(name: str) -> None:
        idle = 0
        while idle < 30:
            tickets = runtime.engine.claim(name, ["windows"], 2)
            if not tickets:
                idle += 1
                time.sleep(0.02)
                continue
            idle = 0
            for ticket in tickets:
                account = ticket.input["account"]
                with guard:
                    claimed.append(ticket.job_id)
                    if account in holders:
                        violations.append(f"{account} 同时被 {holders[account]} 和 {name} 占用")
                    holders[account] = name
                time.sleep(0.02)
                with guard:
                    holders.pop(account, None)
                outcome = "found" if ticket.agent == "t_verify" else "ok"
                runtime.engine.complete_job(ticket.job_id, name, outcome=outcome, output={"post_id": "p"})

    threads = [threading.Thread(target=work, args=(f"w{number}",)) for number in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)

    assert not violations, violations
    assert len(claimed) == len(set(claimed)), "有任务被领了两次"
    assert len(claimed) == 24  # 12 条成片 × （上传 + 核实）
