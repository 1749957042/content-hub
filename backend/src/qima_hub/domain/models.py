"""业务数据表（评审区）。改表结构 = 改这个文件 + 生成迁移文件（uv run qima-hub db revision -m 说明）+ 架构组评审。

规矩：
1. 每张表都以「编号」为主键或唯一键（主播代号、账号编号、脚本编号、成片编号、帖子 ID），写入一律 upsert，可以重复执行。
2. 人维护的配置（主播、账号、发布规则）以飞书为准，定时同步进来，程序不改。
3. 程序产生的数据（脚本、成片、帖子、每日数据）以这里为准，再同步到飞书给人看。
4. 人工确认过的匹配（posts.confirmed = True）程序永远不改——旧系统 --keep-confirmed 的规则。
5. 选项值沿用飞书里的中文（如「已排期」），人看飞书和看数据库是同一套说法。
6. 表之间按编号关联，不加外键约束：数据来自飞书和平台，先后不一定一致，对不上的由对账步骤报出来。
7. 每个字段都写 doc（中文说明），类的说明写成「中文名：说明」。ER 图（docs/architecture/tools/render_diagrams.py）和 AI 工具都靠它理解表。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from qima_hub.core.db import Base, JSONType, UTCDateTime

# 成片状态（和飞书「成片发布表」一致）。
# videos.status 只存业务事实；「发布中」「发布失败」由流程运行状态合成显示，见 docs/architecture/diagrams.md 4.5
VIDEO_WAITING = "等待成片"
VIDEO_SCHEDULED = "已排期"
VIDEO_PUBLISHING = "发布中"
VIDEO_TIMED = "已定时"  # 已上传并设好平台定时，等平台到点发出
VIDEO_PUBLISHED = "已发布"  # 平台定时时间已过（不代表程序去后台确认过）
VIDEO_FAILED = "发布失败"
VIDEO_VOID = "作废"
VIDEO_HISTORY = "历史待匹配"

# 帖子和脚本的匹配状态
MATCH_NONE = "未对上"
MATCH_SUSPECTED = "疑似"
MATCH_CONFIRMED = "确定"
MATCH_MANUAL = "人工确认"


class Anchor(Base):
    """主播：飞书主播表的镜像，以飞书为准。"""

    __tablename__ = "anchors"

    code: Mapped[str] = mapped_column(String(16), primary_key=True, doc="主播代号，如 AB、ABS、HMZ")
    name: Mapped[str] = mapped_column(String(64), doc="姓名")
    kind: Mapped[str] = mapped_column(String(16), default="内部", doc="内部 / KOC / 无真人")
    status: Mapped[str] = mapped_column(String(16), default="在用", doc="在用 / 停用")
    feishu_record_id: Mapped[str | None] = mapped_column(String(64), doc="飞书记录 ID")
    synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime, doc="最后一次从飞书同步")


class Account(Base):
    """账号：一个平台账号，飞书账号表的镜像。被封换新号时编号不变，第几代加一。"""

    __tablename__ = "accounts"

    code: Mapped[str] = mapped_column(String(16), primary_key=True, doc="账号编号，如 TK26、IG28、TK103")
    platform: Mapped[str] = mapped_column(String(16), doc="TikTok / Instagram")
    name: Mapped[str] = mapped_column(String(128), default="", doc="平台上的账号名")
    home_url: Mapped[str | None] = mapped_column(String(500), doc="主页链接")
    anchor_code: Mapped[str | None] = mapped_column(String(16), index=True, doc="当前主播代号")
    publish_group: Mapped[str | None] = mapped_column(String(32), doc="发布分组：高频 / 中频 / 低频")
    status: Mapped[str] = mapped_column(String(16), default="正常", doc="正常 / 限流 / 封禁 / 停用")
    browser_window: Mapped[str | None] = mapped_column(String(32), doc="比特浏览器窗口编号")
    fixed_tags: Mapped[str] = mapped_column(Text, default="", doc="固定标签")
    ending_text: Mapped[str] = mapped_column(Text, default="", doc="结尾文字，如风险提示")
    generation: Mapped[int] = mapped_column(Integer, default=1, doc="第几代，换号加一")
    enabled_on: Mapped[date | None] = mapped_column(Date, doc="启用日期")
    disabled_on: Mapped[date | None] = mapped_column(Date, doc="停用日期")
    feishu_record_id: Mapped[str | None] = mapped_column(String(64), doc="飞书记录 ID")
    synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime, doc="最后一次从飞书同步")


class PublishRule(Base):
    """发布规则：一个发布分组（高频、中频、低频），飞书发布规则表的镜像。时间点是沙特时间。"""

    __tablename__ = "publish_rules"

    group_name: Mapped[str] = mapped_column(String(32), primary_key=True, doc="分组名")
    daily_count: Mapped[int] = mapped_column(Integer, default=1, doc="每个账号每天几条")
    time_points: Mapped[list[str]] = mapped_column(JSONType, default=list, doc="推荐时间点，如 13:00、18:00")
    jitter_minutes: Mapped[int] = mapped_column(Integer, default=30, doc="前后随机浮动几分钟")
    synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime, doc="最后一次从飞书同步")


class Script(Base):
    """脚本：一篇定稿的稿子。"""

    __tablename__ = "scripts"

    code: Mapped[str] = mapped_column(String(48), primary_key=True, doc="脚本编号，如 AB-1210-01")
    anchor_code: Mapped[str] = mapped_column(String(16), index=True, doc="主播代号")
    script_date: Mapped[date] = mapped_column(Date, index=True, doc="脚本日期，年份已推断")
    seq: Mapped[int] = mapped_column(Integer, doc="当天第几条")
    title_zh: Mapped[str] = mapped_column(Text, default="", doc="中文标题，不能用来发布")
    title_ar: Mapped[str] = mapped_column(Text, default="", doc="阿语发布标题，发布只用它")
    content_type: Mapped[str] = mapped_column(String(8), default="常规", doc="常规 / 即时")
    status: Mapped[str] = mapped_column(String(8), default="定稿", doc="草稿 / 定稿 / 作废 / 历史")
    doc_url: Mapped[str | None] = mapped_column(String(500), doc="脚本文档链接")
    benchmark_url: Mapped[str | None] = mapped_column(String(500), doc="对标视频链接")
    body: Mapped[str] = mapped_column(Text, default="", doc="脚本正文")
    tags: Mapped[dict[str, Any]] = mapped_column(
        JSONType, default=dict, doc="标签：来源、选题类型、结构、开头"
    )
    source: Mapped[str] = mapped_column(String(32), default="", doc="从哪导入：飞书表、Google 表、写稿流程")
    draft_code: Mapped[str | None] = mapped_column(String(32), doc="稿件编号，如 G261208-0137")
    feishu_record_id: Mapped[str | None] = mapped_column(String(64), doc="飞书记录 ID")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, doc="入库时间")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, doc="最后更新")


class Video(Base):
    """成片：一条成片在一个账号上的一次发布。"""

    __tablename__ = "videos"

    code: Mapped[str] = mapped_column(String(64), primary_key=True, doc="成片编号，如 AB-1210-01-TK26")
    script_code: Mapped[str] = mapped_column(String(48), index=True, doc="脚本编号")
    account_code: Mapped[str] = mapped_column(String(16), index=True, doc="发布账号")
    platform: Mapped[str] = mapped_column(String(16), doc="TikTok / Instagram")
    status: Mapped[str] = mapped_column(
        String(16), index=True, default=VIDEO_WAITING, doc="业务状态，见成片状态图"
    )
    video_url: Mapped[str | None] = mapped_column(String(500), doc="视频文件链接")
    video_name: Mapped[str | None] = mapped_column(String(300), doc="视频文件名")
    cover_url: Mapped[str | None] = mapped_column(String(500), doc="封面链接")
    planned_at: Mapped[datetime | None] = mapped_column(UTCDateTime, doc="计划发布时间")
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, doc="实际发布时间")
    post_id: Mapped[str | None] = mapped_column(String(64), index=True, doc="帖子 ID，发布时取回")
    post_url: Mapped[str | None] = mapped_column(String(500), doc="帖子链接")
    fail_reason: Mapped[str | None] = mapped_column(Text, doc="最近一次失败原因")
    feishu_record_id: Mapped[str | None] = mapped_column(String(64), doc="飞书记录 ID")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, doc="建立时间")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, doc="最后更新")


class Post(Base):
    """帖子：平台上采集到的一条帖子。优先按帖子 ID 对上成片，对不上再按标题相似度。"""

    __tablename__ = "posts"
    __table_args__ = (UniqueConstraint("platform", "post_id", name="uq_posts_platform_post"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, doc="自增 ID")
    platform: Mapped[str] = mapped_column(String(16), doc="TikTok / Instagram")
    post_id: Mapped[str] = mapped_column(String(64), doc="平台上的帖子 ID")
    account_code: Mapped[str] = mapped_column(String(16), index=True, doc="账号编号")
    video_code: Mapped[str | None] = mapped_column(String(64), index=True, doc="对上的成片编号")
    url: Mapped[str | None] = mapped_column(String(500), doc="帖子链接")
    caption: Mapped[str] = mapped_column(Text, default="", doc="帖子文案")
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime, doc="发布时间")
    match_status: Mapped[str] = mapped_column(
        String(8), default=MATCH_NONE, doc="未对上 / 疑似 / 确定 / 人工确认"
    )
    match_score: Mapped[float | None] = mapped_column(Float, doc="标题相似度")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False, doc="人工确认过，程序永远不改")
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, doc="第一次采到")
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, doc="最近一次采到")


class PostMetricDaily(Base):
    """帖子每日数据：每条帖子每天一份快照（A5），用来画增长曲线、算发布后 24、48、72 小时的表现。"""

    __tablename__ = "post_metrics_daily"

    platform: Mapped[str] = mapped_column(String(16), primary_key=True, doc="TikTok / Instagram")
    post_id: Mapped[str] = mapped_column(String(64), primary_key=True, doc="帖子 ID")
    day: Mapped[date] = mapped_column(Date, primary_key=True, doc="哪一天，沙特日期")
    views: Mapped[int | None] = mapped_column(Integer, doc="播放")
    likes: Mapped[int | None] = mapped_column(Integer, doc="点赞")
    comments: Mapped[int | None] = mapped_column(Integer, doc="评论")
    shares: Mapped[int | None] = mapped_column(Integer, doc="分享")
    saves: Mapped[int | None] = mapped_column(Integer, doc="收藏")
    source: Mapped[str] = mapped_column(
        String(32), default="", doc="数据来源：公开主页、创作者后台、官方接口"
    )
    collected_at: Mapped[datetime] = mapped_column(UTCDateTime, doc="采集时间")


class AccountMetricDaily(Base):
    """账号每日数据：每个账号每天一份汇总。"""

    __tablename__ = "account_metrics_daily"

    account_code: Mapped[str] = mapped_column(String(16), primary_key=True, doc="账号编号")
    day: Mapped[date] = mapped_column(Date, primary_key=True, doc="哪一天，沙特日期")
    followers: Mapped[int | None] = mapped_column(Integer, doc="粉丝数")
    posts_14d: Mapped[int | None] = mapped_column(Integer, doc="近 14 天帖子数")
    views_14d: Mapped[int | None] = mapped_column(Integer, doc="近 14 天播放")
    source: Mapped[str] = mapped_column(String(32), default="", doc="数据来源")
    collected_at: Mapped[datetime] = mapped_column(UTCDateTime, doc="采集时间")
