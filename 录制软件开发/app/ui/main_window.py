"""主窗口：预览 + 控制 + 状态，编排各后台线程。"""
from __future__ import annotations

import time
from collections import deque
from typing import Any

import cv2
from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import audio, diskmon
from app.camera import CameraWorker
from app.config import ConfigStore
from app.framebuffer import FrameBuffer
from app.history import HistoryStore
from app.logger import get_logger
from app.recorder import Recorder
from app.scanner import ScannerWorker
from app.ui.history_dialog import HistoryDialog
from app.ui.settings_dialog import SettingsDialog
from app.ui.video_panel import VideoPanel

log = get_logger("ui")

_PREVIEW_INTERVAL_MS = 33


def _frame_to_qimage(frame: Any) -> QImage | None:
    if frame is None:
        return None
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    h, w, ch = rgb.shape
    return QImage(rgb.data, w, h, ch * w, QImage.Format_RGB888).copy()


class MainWindow(QMainWindow):
    def __init__(self, config: ConfigStore, history: HistoryStore):
        super().__init__()
        self._config = config
        self._history = history

        self.setWindowTitle("双摄像头开箱取证录制")
        self.resize(1280, 800)

        # 共享帧缓冲
        self._buf_open = FrameBuffer()
        self._buf_tracking = FrameBuffer()

        # 最近单号（重复检测）
        self._recent_nos: deque[str] = deque(maxlen=100)

        self._setup_ui()
        self._setup_workers()
        self._setup_timer()

    # ================= UI =================
    def _setup_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # 预览面板
        self.video_panel = VideoPanel(self._config)
        root.addWidget(self.video_panel, 1)

        # 控制栏
        bar = QHBoxLayout()
        self.btn_record = QPushButton("开始录制")
        self.btn_record.setObjectName("primary")
        self.btn_record.setFixedHeight(36)
        self.btn_record.clicked.connect(self._on_record_clicked)
        bar.addWidget(self.btn_record)

        self.btn_settings = QPushButton("设置")
        self.btn_settings.clicked.connect(self._open_settings)
        bar.addWidget(self.btn_settings)

        self.btn_history = QPushButton("历史记录")
        self.btn_history.clicked.connect(self._open_history)
        bar.addWidget(self.btn_history)

        bar.addStretch(1)

        self.lbl_current = QLabel("当前单号：—")
        self.lbl_current.setStyleSheet("color:#2f6fed; font-weight:bold;")
        bar.addWidget(self.lbl_current)
        root.addLayout(bar)

        # 状态栏
        sb = self.statusBar()
        self.lbl_state = QLabel("状态：空闲")
        self.lbl_scan = QLabel("扫码监听：未启用")
        self.lbl_elapsed = QLabel("时长：00:00")
        self.lbl_cam_a = QLabel("开箱摄像头：未连接")
        self.lbl_cam_b = QLabel("单号摄像头：未连接")
        self.lbl_disk = QLabel("磁盘：—")
        sb.addWidget(self.lbl_state)
        sb.addWidget(self.lbl_scan)
        sb.addPermanentWidget(self.lbl_elapsed)
        sb.addPermanentWidget(self.lbl_cam_a)
        sb.addPermanentWidget(self.lbl_cam_b)
        sb.addPermanentWidget(self.lbl_disk)

    def _setup_workers(self) -> None:
        cfg = self._config
        cam_w = int(cfg.get("cameras", "resolution", "width", default=1920) or 1920)
        cam_h = int(cfg.get("cameras", "resolution", "height", default=1080) or 1080)
        cam_fps = int(cfg.get("cameras", "fps", default=30) or 30)
        open_idx = int(cfg.get("cameras", "open_camera_index", default=0) or 0)
        track_idx = int(cfg.get("cameras", "tracking_camera_index", default=1) or 1)

        self.cam_a = CameraWorker(open_idx, self._buf_open, cam_w, cam_h, cam_fps)
        self.cam_b = CameraWorker(track_idx, self._buf_tracking, cam_w, cam_h, cam_fps)
        self.cam_a.stateChanged.connect(lambda idx, ok: self._on_camera_state(0, idx, ok))
        self.cam_b.stateChanged.connect(lambda idx, ok: self._on_camera_state(1, idx, ok))
        self.cam_a.fatalError.connect(self._on_camera_fatal)
        self.cam_b.fatalError.connect(self._on_camera_fatal)

        self.scanner = ScannerWorker(self._config)
        self.scanner.scanDetected.connect(self._on_scan)
        self.scanner.hotkeyF9.connect(self._on_record_clicked)
        self.scanner.error.connect(self._on_scanner_error)
        self.scanner.hookReady.connect(self._on_hook_ready)

        self.recorder = Recorder(self._buf_open, self._buf_tracking, self._config, self._history)
        self.recorder.stateChanged.connect(self._on_state_changed)
        self.recorder.elapsedTick.connect(self._on_elapsed)
        self.recorder.error.connect(self._on_error)
        self.recorder.recordSaved.connect(self._on_record_saved)

        self.cam_a.start()
        self.cam_b.start()
        self.scanner.start()
        self.recorder.start()

        self._refresh_disk_label()

    def _setup_timer(self) -> None:
        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(_PREVIEW_INTERVAL_MS)
        self._preview_timer.timeout.connect(self._update_preview)
        self._preview_timer.start()

        self._disk_timer = QTimer(self)
        self._disk_timer.setInterval(5000)
        self._disk_timer.timeout.connect(self._refresh_disk_label)
        self._disk_timer.start()

    # ================= 预览 =================
    def _update_preview(self) -> None:
        got_a = self._buf_open.get()
        got_b = self._buf_tracking.get()
        open_img = _frame_to_qimage(got_a[0]) if got_a else None
        tracking_img = _frame_to_qimage(got_b[0]) if got_b else None
        self.video_panel.set_frames(open_img, tracking_img)

    # ================= 扫码 / 录制 =================
    def _on_scan(self, no: str) -> None:
        if not no:
            return
        self.statusBar().showMessage(f"扫码：{no}", 4000)
        if self.recorder.is_recording():
            if self._config.get("continuous_mode", default=True):
                self._begin_recording(no)
            else:
                self.statusBar().showMessage("录制中，非连续模式已忽略新扫码", 3000)
        else:
            self._begin_recording(no)

    def _begin_recording(self, no: str) -> None:
        if no in self._recent_nos:
            self.statusBar().showMessage(f"⚠ 重复单号：{no}，请确认", 5000)
        self._recent_nos.append(no)

        if self._disk_low():
            QMessageBox.warning(self, "磁盘空间不足", "保存盘剩余空间低于预警阈值，无法开始录制。")
            return

        self.lbl_current.setText(f"当前单号：{no}")
        self.video_panel.set_watermark(no)
        self.recorder.start_record(no)
        if self._config.get("scanner", "beep", default=True):
            audio.beep()

    def _on_record_clicked(self) -> None:
        if self.recorder.is_recording():
            self.recorder.stop_record()
            self.statusBar().showMessage("停止录制…", 3000)
        else:
            no, ok = QInputDialog.getText(
                self, "手动开始录制", "单号（留空使用时间戳）："
            )
            if not ok:
                return
            no = no.strip() or time.strftime("MANUAL%Y%m%d%H%M%S")
            self._begin_recording(no)

    def _disk_low(self) -> bool:
        base = self._config.get("output", "base_path", default="D:\\ReturnRecords") or "."
        warn_gb = float(self._config.get("disk_warning_gb", default=5) or 5)
        return diskmon.is_low_space(base, warn_gb)

    # ================= 状态回填 =================
    def _on_state_changed(self, state: str) -> None:
        mapping = {"IDLE": "空闲", "RECORDING": "录制中", "SAVING": "保存中"}
        self.lbl_state.setText(f"状态：{mapping.get(state, state)}")
        recording = state == "RECORDING"
        self.btn_record.setText("停止录制" if recording else "开始录制")
        self.btn_record.setObjectName("danger" if recording else "primary")
        # 重新应用样式
        self.btn_record.style().unpolish(self.btn_record)
        self.btn_record.style().polish(self.btn_record)
        if state == "IDLE":
            self.lbl_elapsed.setText("时长：00:00")

    def _on_elapsed(self, sec: int) -> None:
        self.lbl_elapsed.setText(f"时长：{sec // 60:02d}:{sec % 60:02d}")

    def _on_camera_state(self, slot: int, idx: int, ok: bool) -> None:
        name = "开箱摄像头" if slot == 0 else "单号摄像头"
        text = f"{name}[{idx}]：" + ("已连接" if ok else "连接中断")
        lbl = self.lbl_cam_a if slot == 0 else self.lbl_cam_b
        lbl.setText(text)
        lbl.setStyleSheet("color:#3ddc84;" if ok else "color:#f05555;")

    def _on_camera_fatal(self, idx: int, msg: str) -> None:
        log.warning(msg)
        self.statusBar().showMessage(msg, 6000)

    def _on_scanner_error(self, msg: str) -> None:
        QMessageBox.warning(self, "扫码监听不可用", msg + "\n\n请以管理员身份重新运行本程序。")

    def _on_hook_ready(self, ok: bool) -> None:
        if ok:
            self.lbl_scan.setText("扫码监听：已启用")
            self.lbl_scan.setStyleSheet("color:#3ddc84;")
        else:
            self.lbl_scan.setText("扫码监听：未启用")
            self.lbl_scan.setStyleSheet("color:#f05555;")

    def _on_error(self, msg: str) -> None:
        log.error(msg)
        self.statusBar().showMessage(f"错误：{msg}", 8000)

    def _on_record_saved(self, record: dict[str, Any]) -> None:
        self.statusBar().showMessage(
            f"已保存：{record['tracking_no']} ({record['duration_sec']:.1f}s) {record['file_path']}",
            8000,
        )
        self.lbl_current.setText("当前单号：—")
        self.video_panel.set_watermark("")

    # ================= 磁盘 =================
    def _refresh_disk_label(self) -> None:
        base = self._config.get("output", "base_path", default="D:\\ReturnRecords") or "."
        free = diskmon.free_space_gb(base)
        if free is None:
            self.lbl_disk.setText("磁盘：—")
        else:
            self.lbl_disk.setText(f"磁盘剩余：{free:.1f} GB")

    # ================= 对话框 =================
    def _open_settings(self) -> None:
        dlg = SettingsDialog(self._config, self)
        if dlg.exec():
            # 摄像头索引/分辨率变化需重启摄像头线程
            self._restart_cameras()

    def _open_history(self) -> None:
        dlg = HistoryDialog(self._history, self)
        dlg.exec()

    def _restart_cameras(self) -> None:
        self.cam_a.stop()
        self.cam_b.stop()
        self.cam_a.wait(3000)
        self.cam_b.wait(3000)
        # 重建线程（QThread 不可重启）
        cfg = self._config
        cam_w = int(cfg.get("cameras", "resolution", "width", default=1920) or 1920)
        cam_h = int(cfg.get("cameras", "resolution", "height", default=1080) or 1080)
        cam_fps = int(cfg.get("cameras", "fps", default=30) or 30)
        open_idx = int(cfg.get("cameras", "open_camera_index", default=0) or 0)
        track_idx = int(cfg.get("cameras", "tracking_camera_index", default=1) or 1)

        self.cam_a = CameraWorker(open_idx, self._buf_open, cam_w, cam_h, cam_fps)
        self.cam_b = CameraWorker(track_idx, self._buf_tracking, cam_w, cam_h, cam_fps)
        self.cam_a.stateChanged.connect(lambda idx, ok: self._on_camera_state(0, idx, ok))
        self.cam_b.stateChanged.connect(lambda idx, ok: self._on_camera_state(1, idx, ok))
        self.cam_a.fatalError.connect(self._on_camera_fatal)
        self.cam_b.fatalError.connect(self._on_camera_fatal)
        self.cam_a.start()
        self.cam_b.start()

    # ================= 退出 =================
    def closeEvent(self, event: Any) -> None:  # noqa: N802
        log.info("关闭主窗口，停止后台线程")
        self._preview_timer.stop()
        self._disk_timer.stop()

        self.recorder.shutdown()
        self.recorder.wait(5000)

        self.scanner.stop()
        self.scanner.wait(3000)

        self.cam_a.stop()
        self.cam_b.stop()
        self.cam_a.wait(3000)
        self.cam_b.wait(3000)

        event.accept()
