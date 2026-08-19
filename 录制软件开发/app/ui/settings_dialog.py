"""设置对话框：摄像头 / 输出 / 画中画 / 水印 / 扫码 参数编辑。"""
from __future__ import annotations

import os
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


class SettingsDialog(QDialog):
    def __init__(self, config: Any, parent: QWidget | None = None):
        super().__init__(parent)
        self._config = config
        self.setWindowTitle("设置")
        self.setMinimumSize(520, 640)

        self._build()

    # ---- 构建 ----
    def _build(self) -> None:
        root = QVBoxLayout(self)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        self._form_root = QVBoxLayout(container)

        self._form_root.addWidget(self._cameras_group())
        self._form_root.addWidget(self._output_group())
        self._form_root.addWidget(self._pip_group())
        self._form_root.addWidget(self._watermark_group())
        self._form_root.addWidget(self._scanner_group())
        self._form_root.addWidget(self._misc_group())
        self._form_root.addStretch(1)

        scroll.setWidget(container)
        root.addWidget(scroll)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    # ---- 各分区 ----
    def _cameras_group(self) -> QGroupBox:
        g = QGroupBox("摄像头")
        f = QFormLayout(g)
        cfg = self._config

        self.sp_open_idx = self._spin(cfg.get("cameras", "open_camera_index", default=0))
        self.sp_track_idx = self._spin(cfg.get("cameras", "tracking_camera_index", default=1))
        self.sp_cam_w = self._spin(cfg.get("cameras", "resolution", "width", default=1920), 1, 7680)
        self.sp_cam_h = self._spin(cfg.get("cameras", "resolution", "height", default=1080), 1, 4320)
        self.sp_cam_fps = self._spin(cfg.get("cameras", "fps", default=30), 1, 120)

        f.addRow("开箱摄像头索引", self.sp_open_idx)
        f.addRow("单号摄像头索引", self.sp_track_idx)
        f.addRow("采集分辨率 宽", self.sp_cam_w)
        f.addRow("采集分辨率 高", self.sp_cam_h)
        f.addRow("采集帧率", self.sp_cam_fps)
        return g

    def _output_group(self) -> QGroupBox:
        g = QGroupBox("输出 / 录制")
        f = QFormLayout(g)
        cfg = self._config

        path_row = QHBoxLayout()
        self.le_base_path = QLineEdit(cfg.get("output", "base_path", default="D:\\ReturnRecords"))
        btn_browse = QPushButton("浏览…")
        btn_browse.clicked.connect(self._browse_path)
        path_row.addWidget(self.le_base_path, 1)
        path_row.addWidget(btn_browse)

        self.sp_out_w = self._spin(cfg.get("output", "width", default=1920), 1, 7680)
        self.sp_out_h = self._spin(cfg.get("output", "height", default=1080), 1, 4320)
        self.sp_out_fps = self._spin(cfg.get("output", "fps", default=30), 1, 120)
        self.sp_crf = self._spin(cfg.get("output", "crf", default=23), 0, 51)
        self.sp_max_dur = self._spin(cfg.get("output", "max_duration_sec", default=600), 10, 36000)

        f.addRow("保存目录", path_row)
        f.addRow("输出分辨率 宽", self.sp_out_w)
        f.addRow("输出分辨率 高", self.sp_out_h)
        f.addRow("输出帧率", self.sp_out_fps)
        f.addRow("CRF 码率控制", self.sp_crf)
        f.addRow("最大时长(秒)", self.sp_max_dur)
        return g

    def _pip_group(self) -> QGroupBox:
        g = QGroupBox("画中画（单号画面）")
        f = QFormLayout(g)
        cfg = self._config

        self.sp_pip_w = self._spin(cfg.get("pip", "width", default=480), 1, 1920)
        self.sp_pip_h = self._spin(cfg.get("pip", "height", default=270), 1, 1080)
        self.sp_pip_x = self._spin(cfg.get("pip", "x", default=0), 0, 1920)
        self.sp_pip_y = self._spin(cfg.get("pip", "y", default=0), 0, 1080)

        f.addRow("宽度", self.sp_pip_w)
        f.addRow("高度", self.sp_pip_h)
        f.addRow("X 位置", self.sp_pip_x)
        f.addRow("Y 位置", self.sp_pip_y)
        hint = QLabel("也可在预览区直接拖拽/缩放画中画框")
        hint.setStyleSheet("color:#7a8088;")
        f.addRow("", hint)
        return g

    def _watermark_group(self) -> QGroupBox:
        g = QGroupBox("水印")
        f = QFormLayout(g)
        cfg = self._config

        self.chk_wm_no = QCheckBox("显示单号")
        self.chk_wm_no.setChecked(bool(cfg.get("watermark", "show_tracking_no", default=True)))
        self.chk_wm_time = QCheckBox("显示时间")
        self.chk_wm_time.setChecked(bool(cfg.get("watermark", "show_time", default=True)))
        self.sp_wm_scale = QDoubleSpinBox()
        self.sp_wm_scale.setRange(0.3, 5.0)
        self.sp_wm_scale.setSingleStep(0.1)
        self.sp_wm_scale.setValue(float(cfg.get("watermark", "font_scale", default=1.4)))

        f.addRow("单号", self.chk_wm_no)
        f.addRow("时间", self.chk_wm_time)
        f.addRow("字号", self.sp_wm_scale)
        return g

    def _scanner_group(self) -> QGroupBox:
        g = QGroupBox("扫码枪")
        f = QFormLayout(g)
        cfg = self._config

        self.chk_scan_enabled = QCheckBox("启用扫码监听")
        self.chk_scan_enabled.setChecked(bool(cfg.get("scanner", "enabled", default=True)))
        self.le_prefix = QLineEdit(cfg.get("scanner", "prefix", default=""))
        self.le_suffix = QLineEdit(cfg.get("scanner", "suffix", default=""))
        self.sp_min_len = self._spin(cfg.get("scanner", "min_length", default=6), 1, 100)
        self.sp_max_len = self._spin(cfg.get("scanner", "max_length", default=40), 1, 100)
        self.sp_inter_key = self._spin(cfg.get("scanner", "inter_key_ms", default=40), 5, 500)
        self.chk_beep = QCheckBox("识别成功提示音")
        self.chk_beep.setChecked(bool(cfg.get("scanner", "beep", default=True)))

        f.addRow("启用", self.chk_scan_enabled)
        f.addRow("前缀", self.le_prefix)
        f.addRow("后缀", self.le_suffix)
        f.addRow("最小长度", self.sp_min_len)
        f.addRow("最大长度", self.sp_max_len)
        f.addRow("击键间隔(ms)", self.sp_inter_key)
        f.addRow("提示音", self.chk_beep)
        return g

    def _misc_group(self) -> QGroupBox:
        g = QGroupBox("其他")
        f = QFormLayout(g)
        cfg = self._config

        self.chk_continuous = QCheckBox("连续模式（录制中扫新码自动分段）")
        self.chk_continuous.setChecked(bool(cfg.get("continuous_mode", default=True)))
        self.sp_disk_warn = QDoubleSpinBox()
        self.sp_disk_warn.setRange(0.5, 1000.0)
        self.sp_disk_warn.setValue(float(cfg.get("disk_warning_gb", default=5)))

        f.addRow("连续模式", self.chk_continuous)
        f.addRow("磁盘预警(GB)", self.sp_disk_warn)
        return g

    # ---- 工具 ----
    @staticmethod
    def _spin(value: Any, lo: int = 0, hi: int = 999999) -> QSpinBox:
        sp = QSpinBox()
        sp.setRange(lo, hi)
        sp.setValue(int(value or 0))
        return sp

    def _browse_path(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择保存目录", self.le_base_path.text())
        if d:
            self.le_base_path.setText(os.path.normpath(d))

    # ---- 保存 ----
    def _on_accept(self) -> None:
        c = self._config
        c.set_many(
            (self.sp_open_idx.value(), "cameras", "open_camera_index"),
            (self.sp_track_idx.value(), "cameras", "tracking_camera_index"),
            (self.sp_cam_w.value(), "cameras", "resolution", "width"),
            (self.sp_cam_h.value(), "cameras", "resolution", "height"),
            (self.sp_cam_fps.value(), "cameras", "fps"),

            (self.le_base_path.text().strip(), "output", "base_path"),
            (self.sp_out_w.value(), "output", "width"),
            (self.sp_out_h.value(), "output", "height"),
            (self.sp_out_fps.value(), "output", "fps"),
            (self.sp_crf.value(), "output", "crf"),
            (self.sp_max_dur.value(), "output", "max_duration_sec"),

            (self.sp_pip_w.value(), "pip", "width"),
            (self.sp_pip_h.value(), "pip", "height"),
            (self.sp_pip_x.value(), "pip", "x"),
            (self.sp_pip_y.value(), "pip", "y"),

            (self.chk_wm_no.isChecked(), "watermark", "show_tracking_no"),
            (self.chk_wm_time.isChecked(), "watermark", "show_time"),
            (round(self.sp_wm_scale.value(), 2), "watermark", "font_scale"),

            (self.chk_scan_enabled.isChecked(), "scanner", "enabled"),
            (self.le_prefix.text().strip(), "scanner", "prefix"),
            (self.le_suffix.text().strip(), "scanner", "suffix"),
            (self.sp_min_len.value(), "scanner", "min_length"),
            (self.sp_max_len.value(), "scanner", "max_length"),
            (self.sp_inter_key.value(), "scanner", "inter_key_ms"),
            (self.chk_beep.isChecked(), "scanner", "beep"),

            (self.chk_continuous.isChecked(), "continuous_mode"),
            (round(self.sp_disk_warn.value(), 1), "disk_warning_gb"),
        )
        self.accept()
