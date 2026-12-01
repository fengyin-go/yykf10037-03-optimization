"""业务路由汇总：盘点交割单 + 跨模块协同 + 通用资源路由。

具体前缀路由必须排在通用资源路由 /api/{module} 之前，
否则 /api/cross-module/...、/api/stocktake/... 会被动态路径抢先匹配。
"""
from __future__ import annotations

from app.routers import cross_module, resource, stocktake

ROUTERS = [stocktake, cross_module, resource]
