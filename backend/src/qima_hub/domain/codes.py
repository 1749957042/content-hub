"""编号规则：整个系统靠编号串起来（脚本 → 成片 → 帖子 → 数据）。评审区。

| 编号       | 例子               | 构成                                                  |
| ---------- | ------------------ | ----------------------------------------------------- |
| 脚本编号   | AB-1210-01         | 主播代号-月日-当天第几条                              |
| 成片编号   | AB-1210-01-TK26    | 脚本编号-发布账号                                      |
| 复刻 K 线  | FK-1209-01-TK03    | 序号按账号各排各的，脚本编号自带账号，成片编号和它相同 |
| 文件名     | 标题-AB-1210-01-TK26.mp4 | 前面可以带标题，编号必须有；封面同名             |

识别是宽松的（沿用旧系统 data/intake.py 的规则），这些写法都认：
- 分隔符：- _ 空格 . 各种长横线、全角符号
- 日期：1127 / 127 / 11.27，前面带年份 2026 也行
- 序号：5 / 05 / 005
- 平台：INS 等同 IG
- 云手机：TK003 等同 TK103（001–020 对应 TK101–TK120）
- 旧代号：HM → HMZ，HMS → HMZS

编号里没有年份。年份按「离参考日期最近」推断（见 infer_year），12 月的脚本在 1 月发布也能算对（A1 跨年）。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import PurePosixPath

# 序号按账号各排各的主播代号：脚本编号自带账号
PER_ACCOUNT_ANCHORS = frozenset({"FK"})
# 改过名的主播代号：旧文件名照样认
RENAMED_ANCHORS = {"HM": "HMZ", "HMS": "HMZS"}

_SEP = r"[-_ .·~—–－‐‑]*"
CODE_IN_TEXT = re.compile(
    rf"(?<![A-Za-z])([A-Za-z]{{1,5}}){_SEP}(?:20\d{{2}}{_SEP})?(\d{{4}}|\d{{3}}|\d{{1,2}}\.\d{{1,2}})"
    rf"{_SEP}(\d{{1,3}}){_SEP}(TK|IG|INS){_SEP}(\d{{1,3}})(?!\d)",
    re.IGNORECASE,
)
SCRIPT_CODE = re.compile(r"^([A-Z]{1,5})-(\d{4})-(\d{2,3})(?:-((?:TK|IG)\d{2,3}))?$")


def normalize_anchor(code: str) -> str:
    upper = code.strip().upper()
    return RENAMED_ANCHORS.get(upper, upper)


def normalize_account(platform: str, digits: str) -> str:
    """TK + 26 → TK26；INS + 28 → IG28；TK + 003（云手机）→ TK103；TK + 5 → TK05。"""
    prefix = "IG" if platform.upper() in ("IG", "INS") else platform.upper()
    if len(digits) == 3 and digits.startswith("0"):
        return f"{prefix}{100 + int(digits)}"
    return f"{prefix}{digits.zfill(2)}"


def day_digits(day: str) -> str:
    """编号里的日期统一成四位：1127、127 → 0127、11.27 → 1127。"""
    if "." in day:
        month, day_of_month = day.split(".")
        return month.zfill(2) + day_of_month.zfill(2)
    return day.zfill(4)


def infer_year(month: int, day: int, reference: date) -> int:
    """编号里只有月日。取离参考日期最近的那一年：参考 2027-01-03 时，1230 → 2026，0102 → 2027。"""
    candidates = []
    for year in (reference.year - 1, reference.year, reference.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            continue
    if not candidates:
        raise ValueError(f"{month} 月 {day} 日不是有效日期")
    return min(candidates, key=lambda candidate: abs((candidate - reference).days)).year


@dataclass(frozen=True)
class VideoCode:
    anchor: str
    mmdd: str
    seq: int
    account: str

    def __str__(self) -> str:
        return f"{self.anchor}-{self.mmdd}-{self.seq:02d}-{self.account}"

    @property
    def script_code(self) -> str:
        base = f"{self.anchor}-{self.mmdd}-{self.seq:02d}"
        return f"{base}-{self.account}" if self.anchor in PER_ACCOUNT_ANCHORS else base

    @property
    def month(self) -> int:
        return int(self.mmdd[:2])

    @property
    def day(self) -> int:
        return int(self.mmdd[2:])

    def script_date(self, reference: date) -> date:
        return date(infer_year(self.month, self.day, reference), self.month, self.day)


def find_video_code(text: str) -> VideoCode | None:
    """从任意文字里找成片编号，取最后出现的那个（文件名常在编号后面多带「-封面」）。"""
    hits = CODE_IN_TEXT.findall(unicodedata.normalize("NFKC", text or ""))
    if not hits:
        return None
    anchor, day, seq, platform, account = hits[-1]
    return VideoCode(
        anchor=normalize_anchor(anchor),
        mmdd=day_digits(day),
        seq=int(seq),
        account=normalize_account(platform, account),
    )


def video_code_for_file(name: str, folder_name: str = "") -> VideoCode | None:
    """一个成片文件的编号：先看所在文件夹名，没有再看文件名（同事改派账号时通常只改文件夹名）。"""
    return find_video_code(folder_name) or find_video_code(PurePosixPath(name).stem)


@dataclass(frozen=True)
class ScriptCode:
    anchor: str
    mmdd: str
    seq: int
    account: str | None = None

    def __str__(self) -> str:
        base = f"{self.anchor}-{self.mmdd}-{self.seq:02d}"
        return f"{base}-{self.account}" if self.account else base


def parse_script_code(text: str) -> ScriptCode | None:
    """严格解析规范写法的脚本编号（数据库、飞书里存的那种）。"""
    match = SCRIPT_CODE.match(unicodedata.normalize("NFKC", text or "").strip().upper())
    if not match:
        return None
    anchor, mmdd, seq, account = match.groups()
    return ScriptCode(anchor=normalize_anchor(anchor), mmdd=mmdd, seq=int(seq), account=account)
