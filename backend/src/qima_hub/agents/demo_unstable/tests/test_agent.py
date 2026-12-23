from __future__ import annotations

import pytest

from qima_hub.agents.demo_unstable.agent import DemoUnstable
from qima_hub.sdk import Retryable
from qima_hub.sdk.testing import FakeContext, run_agent


def test_第一次失败抛可重试错误() -> None:
    with pytest.raises(Retryable):
        run_agent(DemoUnstable, {"fail_times": 1}, FakeContext(attempt=1))


def test_第二次成功() -> None:
    result = run_agent(DemoUnstable, {"fail_times": 1}, FakeContext(attempt=2))
    assert result.data is not None
    assert result.data.model_dump() == {"succeeded_on_attempt": 2}
