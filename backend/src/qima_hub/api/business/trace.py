"""全链路查询（需求 A6）：输入脚本编号、成片编号、帖子 ID 或标题，查到脚本、成片、帖子、数据。

这是业务接口的示例写法：只读数据库，返回明确的数据格式（前端类型据此自动生成）。
"""

from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from qima_hub.api.deps import current_user, db_session
from qima_hub.core.models import FlowRun
from qima_hub.domain.codes import find_video_code, parse_script_code
from qima_hub.domain.models import Post, PostMetricDaily, Script, Video

router = APIRouter(prefix="/trace", tags=["全链路查询"])
MAX_SCRIPTS = 10


class TraceMetric(BaseModel):
    day: date
    views: int | None
    likes: int | None
    comments: int | None
    shares: int | None
    saves: int | None


class TracePost(BaseModel):
    platform: str
    post_id: str
    url: str | None
    published_at: datetime | None
    match_status: str
    confirmed: bool
    latest: TraceMetric | None


class TraceVideo(BaseModel):
    code: str
    account_code: str
    platform: str
    status: str
    video_url: str | None
    cover_url: str | None
    planned_at: datetime | None
    published_at: datetime | None
    post_url: str | None
    posts: list[TracePost]


class TraceScript(BaseModel):
    code: str
    anchor_code: str
    script_date: date
    title_zh: str
    title_ar: str
    status: str
    doc_url: str | None


class TraceRun(BaseModel):
    id: str
    flow_id: str
    business_key: str
    status: str


class TraceItem(BaseModel):
    script: TraceScript | None
    videos: list[TraceVideo]
    runs: list[TraceRun]


class TraceResponse(BaseModel):
    query: str
    items: list[TraceItem]


def _script_codes(session: Session, q: str) -> list[str]:
    """把各种输入都归到脚本编号上。"""
    video_code = find_video_code(q)
    if video_code is not None:
        return [video_code.script_code]
    script_code = parse_script_code(q)
    if script_code is not None:
        return [str(script_code)]
    post = session.scalar(select(Post).where(Post.post_id == q.strip()))
    if post is not None and post.video_code:
        found = find_video_code(post.video_code)
        return [found.script_code] if found else []
    like = f"%{q.strip()}%"
    return list(
        session.scalars(
            select(Script.code)
            .where(or_(Script.title_zh.like(like), Script.title_ar.like(like)))
            .order_by(Script.script_date.desc())
            .limit(MAX_SCRIPTS)
        )
    )


def _latest_metric(session: Session, post: Post) -> TraceMetric | None:
    row = session.scalar(
        select(PostMetricDaily)
        .where(PostMetricDaily.platform == post.platform, PostMetricDaily.post_id == post.post_id)
        .order_by(PostMetricDaily.day.desc())
        .limit(1)
    )
    if row is None:
        return None
    return TraceMetric(
        day=row.day,
        views=row.views,
        likes=row.likes,
        comments=row.comments,
        shares=row.shares,
        saves=row.saves,
    )


@router.get("", response_model=TraceResponse)
def trace(
    q: str = Query(min_length=2, max_length=200, description="脚本编号、成片编号、帖子 ID 或标题里的一段字"),
    session: Session = Depends(db_session),
    _user: str = Depends(current_user),
) -> TraceResponse:
    items: list[TraceItem] = []
    for code in _script_codes(session, q):
        script = session.get(Script, code)
        videos = session.scalars(select(Video).where(Video.script_code == code).order_by(Video.code)).all()
        video_views = []
        for video in videos:
            posts = session.scalars(select(Post).where(Post.video_code == video.code)).all()
            video_views.append(
                TraceVideo(
                    code=video.code,
                    account_code=video.account_code,
                    platform=video.platform,
                    status=video.status,
                    video_url=video.video_url,
                    cover_url=video.cover_url,
                    planned_at=video.planned_at,
                    published_at=video.published_at,
                    post_url=video.post_url,
                    posts=[
                        TracePost(
                            platform=post.platform,
                            post_id=post.post_id,
                            url=post.url,
                            published_at=post.published_at,
                            match_status=post.match_status,
                            confirmed=post.confirmed,
                            latest=_latest_metric(session, post),
                        )
                        for post in posts
                    ],
                )
            )
        keys = [code, *(video.code for video in videos)]
        runs = session.scalars(select(FlowRun).where(FlowRun.business_key.in_(keys))).all()
        if script is None and not video_views and not runs:
            continue
        items.append(
            TraceItem(
                script=TraceScript(
                    code=script.code,
                    anchor_code=script.anchor_code,
                    script_date=script.script_date,
                    title_zh=script.title_zh,
                    title_ar=script.title_ar,
                    status=script.status,
                    doc_url=script.doc_url,
                )
                if script
                else None,
                videos=video_views,
                runs=[
                    TraceRun(id=r.id, flow_id=r.flow_id, business_key=r.business_key, status=r.status)
                    for r in runs
                ],
            )
        )
    return TraceResponse(query=q, items=items)
