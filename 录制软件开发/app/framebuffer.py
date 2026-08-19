"""线程安全的"最新帧"容器：摄像头线程只写，录制/预览线程只读。"""
from __future__ import annotations

import threading
import time
from typing import Any


class FrameBuffer:
    """保存某一路摄像头的最新帧与时间戳。

    ``set`` 覆盖旧帧（只保留最新），``get`` 返回 ``(frame, ts)`` 或 ``None``。
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frame: Any = None
        self._ts: float = 0.0

    def set(self, frame: Any, ts: float | None = None) -> None:
        with self._lock:
            self._frame = frame
            self._ts = ts if ts is not None else time.time()

    def get(self) -> tuple[Any, float] | None:
        with self._lock:
            if self._frame is None:
                return None
            return self._frame, self._ts

    def clear(self) -> None:
        with self._lock:
            self._frame = None
            self._ts = 0.0
