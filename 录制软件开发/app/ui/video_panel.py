"""预览面板：开箱画面铺满 + 单号画面 PiP，支持拖拽/缩放写回配置。"""
from __future__ import annotations

import datetime
from typing import Any

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QImage, QPainter, QColor, QFont
from PySide6.QtWidgets import QWidget

_HANDLE = 14  # 缩放手柄边长（面板像素）


class VideoPanel(QWidget):
    """绘制合成预览。PiP 矩形坐标以"输出分辨率"（如 1920×1080）为基准，
    内部按面板尺寸等比缩放映射；拖拽/缩放写回 config.pip。"""

    pipChanged = Signal()  # 用户通过拖拽/缩放修改了 PiP，通知外部刷新

    def __init__(self, config: Any, parent: QWidget | None = None):
        super().__init__(parent)
        self._config = config
        self._open_img: QImage | None = None
        self._tracking_img: QImage | None = None
        self._current_no = ""

        self.setMouseTracking(True)
        self.setMinimumSize(320, 180)

        self._drag_mode = ""  # "" / "move" / "resize"
        self._drag_offset = (0, 0)

    # ---- 帧输入 ----
    def set_frames(self, open_img: QImage | None, tracking_img: QImage | None) -> None:
        self._open_img = open_img
        self._tracking_img = tracking_img
        self.update()

    def set_watermark(self, tracking_no: str) -> None:
        self._current_no = tracking_no or ""
        self.update()

    # ---- 坐标映射 ----
    def _composite_size(self) -> tuple[int, int]:
        w = int(self._config.get("output", "width", default=1920) or 1920)
        h = int(self._config.get("output", "height", default=1080) or 1080)
        return w, h

    def _pip_rect_cfg(self) -> tuple[int, int, int, int]:
        w = int(self._config.get("pip", "width", default=480) or 480)
        h = int(self._config.get("pip", "height", default=270) or 270)
        x = int(self._config.get("pip", "x", default=0) or 0)
        y = int(self._config.get("pip", "y", default=0) or 0)
        return x, y, w, h

    def _layout(self) -> tuple[float, float, float, float, float]:
        """返回 (ox, oy, dw, dh, scale)：内容区等比缩放后的位置与比例。"""
        pw, ph = self.width(), self.height()
        cw, ch = self._composite_size()
        if cw <= 0 or ch <= 0 or pw <= 0 or ph <= 0:
            return 0.0, 0.0, float(pw), float(ph), 1.0
        scale = min(pw / cw, ph / ch)
        dw, dh = cw * scale, ch * scale
        ox, oy = (pw - dw) / 2, (ph - dh) / 2
        return ox, oy, dw, dh, scale

    def _pip_rect_view(self) -> tuple[float, float, float, float]:
        ox, oy, _dw, _dh, scale = self._layout()
        x, y, w, h = self._pip_rect_cfg()
        return ox + x * scale, oy + y * scale, w * scale, h * scale

    # ---- 绘制 ----
    def paintEvent(self, event: Any) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#101114"))

        ox, oy, dw, dh, _scale = self._layout()
        content = QRectF(ox, oy, dw, dh)

        if self._open_img is not None and not self._open_img.isNull():
            painter.drawImage(content, self._open_img)
        else:
            painter.fillRect(content, QColor("#000000"))

        px, py, pw, ph = self._pip_rect_view()
        pip_rect = QRectF(px, py, pw, ph)
        if self._tracking_img is not None and not self._tracking_img.isNull():
            painter.drawImage(pip_rect, self._tracking_img)
        else:
            painter.fillRect(pip_rect, QColor("#1a1a1a"))

        # 边框 + 缩放手柄
        painter.setPen(QColor("#2f6fed"))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(pip_rect)
        painter.fillRect(QRectF(px + pw - _HANDLE, py + ph - _HANDLE, _HANDLE, _HANDLE),
                         QColor("#2f6fed"))

        self._draw_watermark(painter, ox, oy, dw, dh)

        painter.end()

    def _draw_watermark(self, painter: QPainter, ox: float, oy: float, dw: float, dh: float) -> None:
        """在预览底部绘制"单号 + 时间"，与录制成品保持一致。"""
        cfg = self._config.get("watermark", default={}) or {}
        parts: list[str] = []
        if cfg.get("show_tracking_no", True) and self._current_no:
            parts.append(self._current_no)
        if cfg.get("show_time", True):
            parts.append(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        if not parts:
            return

        text = "   ".join(parts)
        font = QFont("Microsoft YaHei", 13)
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text)
        th = fm.height()

        x = ox + (dw - tw) / 2
        baseline = oy + dh - 24

        # 半透明背景条，保证在亮/暗画面上都可读
        painter.fillRect(QRectF(ox, baseline - th - 8, dw, th + 16), QColor(0, 0, 0, 130))
        # 阴影（描边）
        painter.setPen(QColor(0, 0, 0))
        painter.drawText(int(x) + 1, int(baseline) + 1, text)
        painter.drawText(int(x) - 1, int(baseline) - 1, text)
        # 主体
        painter.setPen(QColor(255, 220, 0))
        painter.drawText(int(x), int(baseline), text)

    # ---- 交互 ----
    def mousePressEvent(self, event: Any) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        px, py, pw, ph = self._pip_rect_view()
        pos = event.position()
        mx, my = pos.x(), pos.y()

        if px + pw - _HANDLE <= mx <= px + pw and py + ph - _HANDLE <= my <= py + ph:
            self._drag_mode = "resize"
        elif px <= mx <= px + pw and py <= my <= py + ph:
            self._drag_mode = "move"
            self._drag_offset = (mx - px, my - py)
        else:
            self._drag_mode = ""
            return
        event.accept()

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802
        if not self._drag_mode:
            return
        ox, oy, _dw, _dh, scale = self._layout()
        if scale <= 0:
            return
        pos = event.position()
        mx, my = pos.x(), pos.y()
        cw, ch = self._composite_size()

        x, y, w, h = self._pip_rect_cfg()
        if self._drag_mode == "move":
            nx = round((mx - ox - self._drag_offset[0]) / scale)
            ny = round((my - oy - self._drag_offset[1]) / scale)
            x = max(0, min(nx, cw - w))
            y = max(0, min(ny, ch - h))
        elif self._drag_mode == "resize":
            nw = round((mx - ox) / scale) - x
            nh = round((my - oy) / scale) - y
            w = max(64, min(nw, cw - x))
            h = max(48, min(nh, ch - y))

        self._write_pip(x, y, w, h)
        event.accept()

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802
        self._drag_mode = ""

    def _write_pip(self, x: int, y: int, w: int, h: int) -> None:
        self._config.set_many((x, "pip", "x"), (y, "pip", "y"),
                              (w, "pip", "width"), (h, "pip", "height"))
        self.update()
        self.pipChanged.emit()
