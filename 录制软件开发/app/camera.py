"""摄像头采集：独立线程读帧 → FrameBuffer，含断线重连。"""
from __future__ import annotations

import time
from typing import Any

import cv2
from PySide6.QtCore import QThread, Signal

from app.framebuffer import FrameBuffer
from app.logger import get_logger

log = get_logger("camera")

MAX_RETRY_BACKOFF = 5.0  # 重连最大等待秒数


def probe_cameras(max_index: int = 8) -> list[int]:
    """枚举可用摄像头索引（0..max_index）。"""
    available: list[int] = []
    for i in range(max_index + 1):
        cap = cv2.VideoCapture(i, cv2.CAP_DSHOW)
        if cap.isOpened():
            available.append(i)
        cap.release()
    return available


class CameraWorker(QThread):
    """采集某一路摄像头并写入 FrameBuffer。

    信号：
    - ``stateChanged(int, bool)``：索引 + 是否已连接。
    - ``fatalError(str)``：无法打开（仅在首次打开失败时发出，便于 UI 提示）。
    """

    stateChanged = Signal(int, bool)
    fatalError = Signal(int, str)

    def __init__(self, index: int, buffer: FrameBuffer, width: int, height: int, fps: int):
        super().__init__()
        self._index = index
        self._buffer = buffer
        self._width = width
        self._height = height
        self._fps = fps
        self._stop = False
        self._cap: Any = None

    @property
    def index(self) -> int:
        return self._index

    # ---- 生命周期 ----
    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        first_open_failed = False
        while not self._stop:
            if not self._open():
                if not first_open_failed:
                    first_open_failed = True
                    self.fatalError.emit(self._index, f"摄像头 {self._index} 无法打开")
                self.stateChanged.emit(self._index, False)
                if self._sleep_backoff():
                    continue
            first_open_failed = False
            self.stateChanged.emit(self._index, True)
            log.info("摄像头 %d 已打开", self._index)
            self._read_loop()
            # 读循环退出（断线或停止）；若未停止则进入重连
            self._close()
            if self._stop:
                break
            self.stateChanged.emit(self._index, False)
            log.warning("摄像头 %d 连接中断，准备重连", self._index)

        self._close()
        self.stateChanged.emit(self._index, False)
        log.info("摄像头 %d 线程退出", self._index)

    # ---- 内部 ----
    def _open(self) -> bool:
        self._close()
        cap = cv2.VideoCapture(self._index, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap.release()
            return False
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._height)
        cap.set(cv2.CAP_PROP_FPS, self._fps)
        self._cap = cap
        return True

    def _close(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception as exc:  # noqa: BLE001
                log.debug("释放摄像头 %d 失败: %s", self._index, exc)
            self._cap = None

    def _sleep_backoff(self) -> bool:
        """指数退避等待；返回 True 表示应继续重试。"""
        attempt = 0
        while not self._stop:
            delay = min(0.5 * (2 ** attempt), MAX_RETRY_BACKOFF)
            attempt += 1
            if self._wait(delay):
                return True
        return False

    def _wait(self, seconds: float) -> bool:
        """等待 seconds 秒，可被 stop 打断；被打断返回 False。"""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self._stop:
                return False
            time.sleep(0.05)
        return True

    def _read_loop(self) -> None:
        while not self._stop:
            ok, frame = self._cap.read()
            if not ok or frame is None:
                return  # 断线
            # 帧过大时降采样到目标分辨率，降低合成压力
            h, w = frame.shape[:2]
            if w != self._width or h != self._height:
                frame = cv2.resize(frame, (self._width, self._height))
            self._buffer.set(frame)
