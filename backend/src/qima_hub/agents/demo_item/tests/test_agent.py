from __future__ import annotations

import pytest

from qima_hub.agents.demo_item.agent import DemoItem
from qima_hub.sdk import Fatal
from qima_hub.sdk.testing import run_agent


def test_乘以二() -> None:
    result = run_agent(DemoItem, {"id": "a", "value": 21})
    assert result.data is not None
    assert result.data.model_dump() == {"doubled": 42}


def test_负数失败() -> None:
    with pytest.raises(Fatal):
        run_agent(DemoItem, {"id": "b", "value": -1})
