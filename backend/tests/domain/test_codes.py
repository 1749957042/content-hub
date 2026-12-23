"""编号规则：整个系统靠编号串起来，旧系统里遇到过的写法都要认。"""

from __future__ import annotations

from datetime import date

import pytest

from qima_hub.domain.codes import find_video_code, infer_year, parse_script_code, video_code_for_file


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("标题-AB-1210-01-TK26", "AB-1210-01-TK26"),
        ("做空确认 ab_1130_5_tk19-封面", "AB-1130-05-TK19"),
        ("AB-11.27-03-INS28", "AB-1127-03-IG28"),
        ("AB-2026-1203-01-TK003", "AB-1203-01-TK103"),
        ("ＡＢ－１２１０－０１－ＴＫ２６", "AB-1210-01-TK26"),
        ("HM-1127-04-TK13", "HMZ-1127-04-TK13"),
        ("旧编号 AB-1201-09-TK19 改成 AB-1201-08-TK19", "AB-1201-08-TK19"),
    ],
)
def test_各种写法的成片编号都认(text: str, expected: str) -> None:
    code = find_video_code(text)
    assert code is not None
    assert str(code) == expected


def test_没有编号返回空() -> None:
    assert find_video_code("做空确认-27") is None


def test_复刻K线的脚本编号自带账号() -> None:
    code = find_video_code("FK-1209-01-TK03")
    assert code is not None
    assert code.script_code == "FK-1209-01-TK03"
    normal = find_video_code("AB-1210-01-TK26")
    assert normal is not None
    assert normal.script_code == "AB-1210-01"


def test_文件夹名优先于文件名() -> None:
    code = video_code_for_file("标题-AB-1201-01-TK19.mp4", folder_name="标题-AB-1201-01-TK26")
    assert code is not None
    assert code.account == "TK26"


@pytest.mark.parametrize(
    ("month", "day", "reference", "year"),
    [
        (12, 30, date(2027, 1, 3), 2026),  # 12 月的脚本 1 月才发
        (1, 2, date(2026, 12, 28), 2027),  # 提前写好的 1 月脚本
        (12, 10, date(2026, 12, 22), 2026),
        (2, 29, date(2028, 2, 20), 2028),
    ],
)
def test_跨年推断年份(month: int, day: int, reference: date, year: int) -> None:
    assert infer_year(month, day, reference) == year


def test_成片编号推断脚本日期() -> None:
    code = find_video_code("AB-1230-01-TK26")
    assert code is not None
    assert code.script_date(date(2027, 1, 2)) == date(2026, 12, 30)


def test_规范脚本编号解析() -> None:
    parsed = parse_script_code("ab-1210-01")
    assert parsed is not None
    assert str(parsed) == "AB-1210-01"
    assert parse_script_code("不是编号") is None
