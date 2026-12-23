from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from qima_hub.agents.demo_greeter.agent import DemoGreeter
from qima_hub.sdk.testing import FakeContext, run_agent


def test_按沙特时间问候() -> None:
    # UTC 06:00 = 沙特 09:00
    ctx = FakeContext(now=datetime(2026, 12, 22, 6, 0, tzinfo=UTC))
    result = run_agent(DemoGreeter, {"name": "小王"}, ctx)
    assert result.outcome == "ok"
    assert result.data is not None
    assert result.data.model_dump()["message"].startswith("早上好，小王")


def test_名字不能为空() -> None:
    with pytest.raises(ValidationError):
        run_agent(DemoGreeter, {"name": ""})
