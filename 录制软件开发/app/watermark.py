"""水印绘制：底部居中，单号 + 秒级时间，描边高亮。"""
from __future__ import annotations

import datetime
from typing import Any

import cv2


def _fmt_time(ts: float | None) -> str:
    dt = datetime.datetime.fromtimestamp(ts) if ts else datetime.datetime.now()
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def draw_watermark(frame: Any, tracking_no: str, ts: float | None, cfg: dict[str, Any]) -> Any:
    """在帧上绘制水印并返回同一帧。

    ``cfg`` 为 config 的 ``watermark`` 段。位置目前仅支持 ``bottom-center``。
    """
    parts: list[str] = []
    if cfg.get("show_tracking_no", True) and tracking_no:
        parts.append(tracking_no)
    if cfg.get("show_time", True):
        parts.append(_fmt_time(ts))
    if not parts:
        return frame

    text = "   ".join(parts)
    h, w = frame.shape[:2]
    font = cv2.FONT_HERSHEY_SIMPLEX
    scale = float(cfg.get("font_scale", 1.4))
    outline_color = tuple(int(c) for c in cfg.get("outline", [0, 0, 0]))
    fill_color = tuple(int(c) for c in cfg.get("color", [0, 255, 255]))
    outline_thickness = int(cfg.get("outline_thickness", 3))
    fill_thickness = max(1, outline_thickness - 1)

    (tw, th), baseline = cv2.getTextSize(text, font, scale, outline_thickness)
    x = (w - tw) // 2
    y = h - 40

    # 描边（先画粗黑字）
    cv2.putText(frame, text, (x, y), font, scale, outline_color, outline_thickness, cv2.LINE_AA)
    # 主体
    cv2.putText(frame, text, (x, y), font, scale, fill_color, fill_thickness, cv2.LINE_AA)
    return frame
