"""业务路由汇总：覆盖筛选工作台路由在前，通用资源路由在后。

顺序很重要：coverage 路由前缀 /api/coverage 不能被 resource 的
动态路由 /api/{module}（含 /api/{module}/{entry_id}）抢先匹配。
"""
from __future__ import annotations

from app.routers import coverage, resource

ROUTERS = [coverage, resource]
