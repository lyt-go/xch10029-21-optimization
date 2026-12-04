"""覆盖筛选与演练补招工作台接口。

固定前缀 /api/coverage，必须在通用动态路由 /api/{module} 之前注册
（见 app/routers/__init__.py 的 ROUTERS 顺序）。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.services.coverage import CoverageError, coverage_service

router = APIRouter(prefix="/api/coverage", tags=["覆盖筛选与补招工作台"])


class ConfirmPayload(BaseModel):
    operator: str | None = None
    note: str | None = None
    force: bool = False


class NotifyPayload(BaseModel):
    entry_ids: list[str] | None = Field(default=None)
    batch_id: str | None = None
    operator: str | None = None
    channel: str | None = None
    note: str | None = None


class VerifyPayload(BaseModel):
    operator: str | None = None
    note: str | None = None


class CheckinPayload(BaseModel):
    person_code: str
    activity_ref: str = "evacuation_drill:3"
    hazard_point: str = "HP-25003"
    checkin_no: str | None = None
    name: str | None = None
    checkin_time: str | None = None
    kind: str = "补签到"
    source: str | None = None
    location: str | None = None
    operator: str | None = None


def _run(fn, *args, **kwargs) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except CoverageError as exc:
        from fastapi import HTTPException

        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/state")
def coverage_state() -> dict[str, Any]:
    """演练工作台完整快照：范围单、名单条目、签到审计、车次、通知台账、事件流。"""
    return coverage_service.state()


@router.get("/filter")
def coverage_filter(activity: str | None = None, drill_id: int | None = None) -> dict[str, Any]:
    """优化后的覆盖筛选：活动作用域去重、跨点剔除、重复签到合并、补招队列。"""
    return coverage_service.filter_view(activity=activity, drill_id=drill_id)


@router.get("/notifications")
def list_notifications(
    activity_ref: str | None = None,
    bus_id: str | None = None,
    person_code: str | None = None,
    entry_id: str | None = None,
) -> dict[str, Any]:
    """正式演练通知台账（可按活动/车次/受众/补招条目回查）。"""
    return coverage_service.list_notifications(
        activity_ref=activity_ref,
        bus_id=bus_id,
        person_code=person_code,
        entry_id=entry_id,
    )


@router.get("/notifications/{notification_no}")
def notification_detail(notification_no: str) -> dict[str, Any]:
    """单条通知回查：原补招人、原候补号、依据范围单与当时用法快照。"""
    return _run(coverage_service.get_notification, notification_no)


@router.post("/buses/{bus_id}/confirm")
def confirm_bus(bus_id: str, payload: ConfirmPayload) -> dict[str, Any]:
    """确认本车：核验真实接收学校人数 vs 余席是否保留给其他用途，留档结论。"""
    return _run(coverage_service.confirm_bus, bus_id, payload.model_dump())


@router.post("/buses/{bus_id}/notify")
def notify_bus(bus_id: str, payload: NotifyPayload) -> dict[str, Any]:
    """在指定车次按补招范围条目办理真实通知（幂等；含新签到冲突拦截与候补号转班留痕）。"""
    return _run(coverage_service.send_bus_notifications, bus_id, payload.model_dump())


@router.post("/buses/{bus_id}/verify")
def verify_bus(bus_id: str, payload: VerifyPayload) -> dict[str, Any]:
    """核验车次实际接收人数及每人原编号，并写入核验记录。"""
    return _run(coverage_service.verify_bus, bus_id, payload.model_dump())


@router.post("/checkins")
def register_checkin(payload: CheckinPayload) -> dict[str, Any]:
    """登记签到/补签到；若与旧通知冲突，只记录处理情况，不改写旧通知。"""
    return _run(coverage_service.register_checkin, payload.model_dump())
