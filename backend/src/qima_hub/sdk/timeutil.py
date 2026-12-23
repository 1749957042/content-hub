"""时间规则：数据库里一律存 UTC；给人看、按业务算（排期、每日 01:00）一律用沙特时间。

不要用 datetime.now()（不带时区），也不要用系统时区——办公室 Windows 的系统时区是 UTC+4，沙特是 UTC+3，
以前就因为这个算错过「还剩多久」。
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

RIYADH = ZoneInfo("Asia/Riyadh")


def now_utc() -> datetime:
    return datetime.now(UTC)


def now_riyadh() -> datetime:
    return datetime.now(RIYADH)


def to_riyadh(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        raise ValueError(
            "这个时间没带时区，不知道是哪里的时间。请用 now_utc()，或者 datetime(..., tzinfo=RIYADH)"
        )
    return moment.astimezone(RIYADH)


def riyadh_today(moment: datetime | None = None) -> date:
    return to_riyadh(moment or now_utc()).date()


def format_riyadh(moment: datetime | None) -> str:
    """给人看的时间：2026-12-22 21:30（沙特）。"""
    if moment is None:
        return "-"
    return to_riyadh(moment).strftime("%Y-%m-%d %H:%M（沙特）")
