"""提示音：winsound 系统蜂鸣，零依赖，不进入录制音轨。"""
from __future__ import annotations

import winsound


def beep(freq: int = 1000, duration_ms: int = 120) -> None:
    """播放一段短促提示音。"""
    try:
        winsound.Beep(freq, duration_ms)
    except RuntimeError:
        # 无扬声器/被占用时退化为系统消息提示音
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
