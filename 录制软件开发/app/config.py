"""配置读写：JSON 文件 + 默认值 + schema 校验 + 即时保存。"""
from __future__ import annotations

import copy
import json
import os
import threading
from typing import Any

from app.logger import get_logger

log = get_logger("config")

# 与实现方案第 6 节一致的默认值。
DEFAULT_CONFIG: dict[str, Any] = {
    "cameras": {
        "open_camera_index": 0,
        "tracking_camera_index": 1,
        "resolution": {"width": 1920, "height": 1080},
        "fps": 30,
    },
    "output": {
        "base_path": "D:\\ReturnRecords",
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "crf": 23,
        "max_duration_sec": 600,
    },
    "pip": {"width": 480, "height": 270, "x": 1320, "y": 60},
    "watermark": {
        "show_tracking_no": True,
        "show_time": True,
        "position": "bottom-center",
        "font_scale": 1.4,
        "color": [0, 255, 255],
        "outline": [0, 0, 0],
        "outline_thickness": 3,
    },
    "scanner": {
        "enabled": True,
        "prefix": "",
        "suffix": "",
        "min_length": 6,
        "max_length": 40,
        "inter_key_ms": 40,
        "beep": True,
    },
    "continuous_mode": True,
    "disk_warning_gb": 5,
}


def _deep_merge(base: dict, override: dict) -> dict:
    """用 override 覆盖 base，未知键保留 base 结构，类型不符时回退到 base 值。"""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key not in result:
            continue
        if isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            # 简单类型校验：int/float/bool/str 尽量保持类型一致
            result[key] = _coerce(value, result[key])
    return result


def _coerce(value: Any, fallback: Any) -> Any:
    if isinstance(fallback, bool):
        return bool(value)
    if isinstance(fallback, int):
        try:
            return int(value)
        except (TypeError, ValueError):
            return fallback
    if isinstance(fallback, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            return fallback
    if isinstance(fallback, list) and isinstance(value, (list, tuple)):
        return list(value)[: len(fallback)]
    return value


class ConfigStore:
    """线程安全的配置容器。改动即时落盘，下次启动自动应用。"""

    def __init__(self, path: str):
        self._path = path
        self._lock = threading.RLock()
        self._data: dict[str, Any] = {}
        self.load()

    # ---- 读写文件 ----
    def load(self) -> None:
        with self._lock:
            self._data = copy.deepcopy(DEFAULT_CONFIG)
            if os.path.exists(self._path):
                try:
                    with open(self._path, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                    if isinstance(loaded, dict):
                        self._data = _deep_merge(DEFAULT_CONFIG, loaded)
                    else:
                        log.warning("config.json 内容非法，使用默认配置")
                except (json.JSONDecodeError, OSError) as exc:
                    log.error("读取 config.json 失败: %s", exc)
            log.info("配置已加载 (%s)", self._path)

    def save(self) -> None:
        with self._lock:
            try:
                tmp = self._path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self._data, f, ensure_ascii=False, indent=2)
                os.replace(tmp, self._path)
            except OSError as exc:
                log.error("保存 config.json 失败: %s", exc)

    # ---- 访问 ----
    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def get(self, *keys: str, default: Any = None) -> Any:
        with self._lock:
            node: Any = self._data
            for key in keys:
                if isinstance(node, dict) and key in node:
                    node = node[key]
                else:
                    return default
            return copy.deepcopy(node)

    def set(self, value: Any, *keys: str) -> None:
        """设置嵌套键并保存。``set(v, "pip", "x")`` 即 config.pip.x = v。"""
        with self._lock:
            node = self._data
            for key in keys[:-1]:
                node = node.setdefault(key, {})
            node[keys[-1]] = value
        self.save()

    def set_many(self, *items: tuple[Any, ...]) -> None:
        """批量设置嵌套键并只保存一次。

        每个 item 形如 ``(value, "pip", "x")``，即 value + 键路径。
        """
        with self._lock:
            for item in items:
                value, *keys = item
                node = self._data
                for key in keys[:-1]:
                    node = node.setdefault(key, {})
                node[keys[-1]] = value
        self.save()
