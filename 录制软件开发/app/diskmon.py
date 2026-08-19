"""磁盘空间监控：录制前/录制中检查保存盘剩余空间。"""
from __future__ import annotations

import os
import shutil

from app.logger import get_logger

log = get_logger("diskmon")

_GB = 1024 ** 3


def free_space_gb(path: str) -> float | None:
    """返回路径所在磁盘的剩余空间（GB）；路径不存在时尝试逐级向上定位。"""
    p = path
    while p and not os.path.exists(p):
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent
    try:
        total, used, free = shutil.disk_usage(p)
        return free / _GB
    except OSError as exc:
        log.error("查询磁盘空间失败 (%s): %s", path, exc)
        return None


def is_low_space(path: str, warning_gb: float) -> bool:
    """剩余空间是否低于告警阈值。查询失败按不告警处理（不误伤录制）。"""
    free = free_space_gb(path)
    if free is None:
        return False
    return free < warning_gb
