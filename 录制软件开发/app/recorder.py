"""录制状态机 + PiP 合成 + ffmpeg 子进程写片。

合成线程按输出 FPS 从两个 FrameBuffer 拉"最新帧"，把开箱画面铺满
1920×1080，单号画面按 pip 配置缩放叠加，再绘制水印，经 rawvideo 管道
写入 ffmpeg stdin（libx264 + 无音轨）。
"""
from __future__ import annotations

import datetime
import os
import re
import subprocess
import threading
import time
from collections import deque
from typing import Any

import cv2
import imageio_ffmpeg
import numpy as np
from PySide6.QtCore import QThread, Signal

from app import history as history_mod
from app.framebuffer import FrameBuffer
from app.logger import get_logger
from app.paths import base_dir
from app.watermark import draw_watermark

log = get_logger("recorder")


class Recorder(QThread):
    """录制线程。

    信号：
    - ``stateChanged(str)``：IDLE / RECORDING / SAVING。
    - ``elapsedTick(int)``：录制已进行秒数（每秒一次）。
    - ``error(str)``：错误信息。
    - ``recordSaved(dict)``：一段录制完成并入库。
    """

    stateChanged = Signal(str)
    elapsedTick = Signal(int)
    error = Signal(str)
    recordSaved = Signal(dict)

    def __init__(
        self,
        buf_open: FrameBuffer,
        buf_tracking: FrameBuffer,
        config: Any,
        history: history_mod.HistoryStore,
    ):
        super().__init__()
        self._buf_open = buf_open
        self._buf_tracking = buf_tracking
        self._config = config
        self._history = history

        self._queue: deque[str] = deque()
        self._cond = threading.Condition()
        self._shutdown = False
        self._stop_current = False
        self._state = "IDLE"

        # 缺帧时冻结上一帧
        self._last_open: Any = None
        self._last_tracking: Any = None

    # ---- 状态 ----
    @property
    def state(self) -> str:
        return self._state

    def is_recording(self) -> bool:
        return self._state == "RECORDING"

    def _set_state(self, state: str) -> None:
        if self._state != state:
            self._state = state
            self.stateChanged.emit(state)

    # ---- 外部控制（线程安全）----
    def start_record(self, tracking_no: str) -> None:
        """开始录制（或在录制中排队下一段，实现连续模式）。"""
        with self._cond:
            self._queue.append(tracking_no)
            self._cond.notify_all()
        log.info("入队录制: %s", tracking_no)

    def stop_record(self) -> None:
        """停止当前录制，并清空排队中的后续段。"""
        with self._cond:
            self._stop_current = True
            self._queue.clear()

    def shutdown(self) -> None:
        with self._cond:
            self._shutdown = True
            self._stop_current = True
            self._queue.clear()
            self._cond.notify_all()

    # ---- 线程入口 ----
    def run(self) -> None:
        while True:
            no = self._await_next()
            if no is None:
                break
            while no is not None:
                self._record_segment(no)
                no = self._dequeue_next()
        self._set_state("IDLE")
        log.info("录制线程退出")

    def _await_next(self) -> str | None:
        with self._cond:
            while not self._queue and not self._shutdown:
                self._cond.wait()
            if not self._queue:
                return None
            return self._queue.popleft()

    def _dequeue_next(self) -> str | None:
        with self._cond:
            return self._queue.popleft() if self._queue else None

    # ---- 单段录制 ----
    def _record_segment(self, tracking_no: str) -> None:
        """录制一段。任何异常都被捕获，保证线程永不崩溃退出。"""
        self._stop_current = False
        self._set_state("RECORDING")

        path: str | None = None
        proc: subprocess.Popen | None = None
        start_wall = time.monotonic()
        start_str = history_mod.now_str()
        ok = True

        try:
            path = self._make_path(tracking_no)
            proc = self._open_ffmpeg(path)
            if proc is None:
                self.error.emit("ffmpeg 启动失败，无法开始录制")
                ok = False
                return

            fps = int(self._config.get("output", "fps", default=30) or 30)
            max_duration = float(self._config.get("output", "max_duration_sec", default=600) or 600)
            frame_interval = 1.0 / max(1, fps)
            last_elapsed = -1
            next_frame_time = start_wall

            log.info("开始录制: %s -> %s", tracking_no, path)

            while not self._stop_current and not self._shutdown:
                elapsed = time.monotonic() - start_wall
                if elapsed >= max_duration:
                    log.info("到达最大时长 %.0fs，自动停止", max_duration)
                    break

                if int(elapsed) != last_elapsed:
                    last_elapsed = int(elapsed)
                    self.elapsedTick.emit(last_elapsed)

                frame = self._composite(tracking_no, time.time())
                if frame is not None and proc.poll() is None:
                    try:
                        proc.stdin.write(frame.tobytes())
                    except (BrokenPipeError, OSError) as exc:
                        log.error("写入 ffmpeg 失败: %s", exc)
                        ok = False
                        break

                next_frame_time += frame_interval
                sleep = next_frame_time - time.monotonic()
                if sleep > 0:
                    time.sleep(sleep)
                else:
                    next_frame_time = time.monotonic()  # 落后则重新同步
        except Exception as exc:  # noqa: BLE001
            log.exception("录制过程中异常")
            self.error.emit(f"录制异常：{exc}")
            ok = False
        finally:
            self._set_state("SAVING")
            end_str = history_mod.now_str()
            duration = time.monotonic() - start_wall
            if proc is not None:
                self._finalize_ffmpeg(proc)

            if path is not None:
                size_mb = self._file_size_mb(path)
                status = "completed" if ok else "error"
                record = {
                    "tracking_no": tracking_no,
                    "start_time": start_str,
                    "end_time": end_str,
                    "duration_sec": round(duration, 2),
                    "file_path": path,
                    "file_size_mb": size_mb,
                    "status": status,
                }
                try:
                    self._history.add_record(
                        tracking_no, start_str, end_str, round(duration, 2),
                        path, size_mb, status,
                    )
                except Exception as exc:  # noqa: BLE001
                    log.error("写入历史记录失败: %s", exc)
                self.recordSaved.emit(record)
                log.info("录制结束: %s (%.2fs, %.2fMB, %s)", tracking_no, duration, size_mb, status)

            self._set_state("IDLE")

    # ---- 合成 ----
    def _composite(self, tracking_no: str, ts: float) -> Any:
        w = int(self._config.get("output", "width", default=1920) or 1920)
        h = int(self._config.get("output", "height", default=1080) or 1080)

        open_frame = self._get_frame(self._buf_open) or self._last_open
        if open_frame is None:
            open_frame = np.zeros((h, w, 3), dtype=np.uint8)
        self._last_open = open_frame
        bg = cv2.resize(open_frame, (w, h))

        pip_w = int(self._config.get("pip", "width", default=480) or 480)
        pip_h = int(self._config.get("pip", "height", default=270) or 270)
        pip_x = int(self._config.get("pip", "x", default=0) or 0)
        pip_y = int(self._config.get("pip", "y", default=0) or 0)

        # 尺寸与位置裁剪到画布内
        pip_w = max(1, min(pip_w, w))
        pip_h = max(1, min(pip_h, h))
        pip_x = max(0, min(pip_x, w - pip_w))
        pip_y = max(0, min(pip_y, h - pip_h))

        tracking_frame = self._get_frame(self._buf_tracking) or self._last_tracking
        if tracking_frame is None:
            tracking_frame = np.zeros((pip_h, pip_w, 3), dtype=np.uint8)
        self._last_tracking = tracking_frame
        pip_img = cv2.resize(tracking_frame, (pip_w, pip_h))
        bg[pip_y: pip_y + pip_h, pip_x: pip_x + pip_w] = pip_img

        watermark_cfg = self._config.get("watermark", default={}) or {}
        draw_watermark(bg, tracking_no, ts, watermark_cfg)
        return bg

    @staticmethod
    def _get_frame(buf: FrameBuffer) -> Any:
        got = buf.get()
        return got[0] if got is not None else None

    # ---- ffmpeg ----
    def _open_ffmpeg(self, path: str) -> subprocess.Popen | None:
        try:
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception as exc:  # noqa: BLE001
            log.error("获取 ffmpeg 可执行文件失败: %s", exc)
            self.error.emit("未找到 ffmpeg 可执行文件")
            return None

        w = int(self._config.get("output", "width", default=1920) or 1920)
        h = int(self._config.get("output", "height", default=1080) or 1080)
        fps = int(self._config.get("output", "fps", default=30) or 30)
        crf = int(self._config.get("output", "crf", default=23) or 23)

        cmd = [
            exe, "-y", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24",
            "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
            "-pix_fmt", "yuv420p", "-an", "-movflags", "+faststart",
            path,
        ]
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except OSError as exc:
            log.error("启动 ffmpeg 失败: %s", exc)
            self.error.emit(f"启动 ffmpeg 失败: {exc}")
            return None
        return proc

    def _finalize_ffmpeg(self, proc: subprocess.Popen | None) -> None:
        """关闭 stdin 触发 ffmpeg 正常收尾，保证 MP4 完整可播。"""
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            log.warning("ffmpeg 收尾超时，强制结束")
            proc.kill()
            try:
                proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                pass
        # 排空 stderr，避免管道堵塞
        if proc.stderr:
            try:
                proc.stderr.read()
            except Exception:  # noqa: BLE001
                pass

    # ---- 文件 ----
    def _resolve_output_dir(self) -> str | None:
        """确定可写的输出根目录；配置路径不可用时逐级回退。"""
        candidates: list[str] = []
        base = self._config.get("output", "base_path", default="") or ""
        if base:
            candidates.append(base)
        candidates.append(os.path.join(os.path.expanduser("~"), "ReturnRecords"))
        candidates.append(os.path.join(base_dir(), "records"))

        seen: set[str] = set()
        for c in candidates:
            c = os.path.abspath(c)
            if c in seen:
                continue
            seen.add(c)
            try:
                os.makedirs(c, exist_ok=True)
                return c
            except OSError as exc:
                log.warning("输出目录不可用 %s: %s", c, exc)
        return None

    def _make_path(self, tracking_no: str) -> str:
        base = self._resolve_output_dir()
        if base is None:
            raise OSError("无法确定可写的保存目录，请检查输出路径设置")

        now = datetime.datetime.now()
        date_dir = now.strftime("%Y-%m-%d")
        dir_path = os.path.join(base, date_dir)
        os.makedirs(dir_path, exist_ok=True)

        safe_no = re.sub(r"[^A-Za-z0-9]", "_", tracking_no)
        stamp = now.strftime("%Y%m%d_%H%M%S")
        path = os.path.join(dir_path, f"{safe_no}_{stamp}.mp4")
        i = 1
        while os.path.exists(path):
            path = os.path.join(dir_path, f"{safe_no}_{stamp}_{i}.mp4")
            i += 1
        return path

    @staticmethod
    def _file_size_mb(path: str) -> float:
        try:
            return round(os.path.getsize(path) / (1024 * 1024), 2)
        except OSError:
            return 0.0
