"""全局扫码监听：WH_KEYBOARD_LL 低层钩子 + 字符缓冲 + 扫码识别 + 按键抑制。

USB 扫码枪本质是 HID 键盘，扫完一串字符后自动发 Enter。本模块在独立线程
安装全局低层钩子，通过"前缀/后缀命中 + 击键间隔 + 内容纯字母数字"三重判据
识别扫码，命中则吞掉按键（不向焦点窗口透传），否则放行。
"""
from __future__ import annotations

import ctypes
import re
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QThread, Signal

from app.logger import get_logger

log = get_logger("scanner")

# ---- Win32 常量 ----
WH_KEYBOARD_LL = 13
HC_ACTION = 0
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
VK_RETURN = 0x0D
VK_SHIFT = 0x10
VK_CAPITAL = 0x14
VK_F9 = 0x78
WM_QUIT = 0x0012

_ALNUM_RE = re.compile(r"^[A-Za-z0-9]+$")


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_void_p),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


_HOOKPROC = ctypes.WINFUNCTYPE(
    ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
)

# ---- Win32 函数签名（保证 64 位下句柄/返回值不被截断）----
_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

_user32.SetWindowsHookExW.restype = ctypes.c_void_p
_user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int, _HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD,
]
_user32.UnhookWindowsHookEx.restype = ctypes.c_int
_user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
_user32.CallNextHookEx.restype = ctypes.c_ssize_t
_user32.CallNextHookEx.argtypes = [
    ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
]
_user32.GetMessageW.argtypes = [
    ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
]
_user32.GetMessageW.restype = ctypes.c_int
_kernel32.GetModuleHandleW.restype = ctypes.c_void_p
_kernel32.GetTickCount.restype = wintypes.DWORD
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


class ScannerWorker(QThread):
    """全局键盘钩子线程。

    信号：
    - ``scanDetected(str)``：识别到一次有效扫码。
    - ``hotkeyF9()``：全局 F9 热键按下。
    - ``error(str)``：钩子安装失败。
    """

    scanDetected = Signal(str)
    hotkeyF9 = Signal()
    error = Signal(str)
    hookReady = Signal(bool)

    def __init__(self, config: Any):
        super().__init__()
        self._config = config  # ConfigStore，运行期动态读取

        self._hook: int | None = None
        self._hook_proc: Any = None
        self._stop = False
        self._tid = 0

        # 缓冲状态（仅钩子线程访问）
        self._buf: list[tuple[str, int]] = []  # (字符, tick)
        self._last_tick = 0

    # ---- 配置快照 ----
    def _scan_cfg(self) -> dict[str, Any]:
        return self._config.get("scanner", default={}) or {}

    # ---- 线程入口 ----
    def stop(self) -> None:
        self._stop = True
        # 向消息队列投递 WM_QUIT 以唤醒 GetMessage 阻塞
        if self._tid:
            try:
                _user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            except Exception:  # noqa: BLE001
                pass

    def run(self) -> None:
        self._tid = _kernel32.GetCurrentThreadId()
        self._hook_proc = _HOOKPROC(self._hook_callback)

        hmod = _kernel32.GetModuleHandleW(None)
        self._hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc, hmod, 0)
        if not self._hook:
            code = _kernel32.GetLastError()
            log.error("安装全局键盘钩子失败 (err=%d)", code)
            self.error.emit(f"全局键盘钩子安装失败 (WinErr={code})，请以管理员身份运行")
            return

        log.info("全局键盘钩子已安装")
        self.hookReady.emit(True)
        msg = MSG()
        while not self._stop:
            ret = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if ret <= 0:
                break
            _user32.TranslateMessage(ctypes.byref(msg))
            _user32.DispatchMessageW(ctypes.byref(msg))

        _user32.UnhookWindowsHookEx(self._hook)
        self._hook = None
        log.info("全局键盘钩子已卸载")

    # ---- 钩子回调（必须快，勿阻塞）----
    def _hook_callback(self, nCode: int, wParam: int, lParam: int) -> int:
        if nCode == HC_ACTION and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
            kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if self._handle_keydown(kb.vkCode, kb):
                return 1  # 吞掉该按键
        return _user32.CallNextHookEx(self._hook, nCode, wParam, lParam)

    def _handle_keydown(self, vk: int, kb: Any) -> bool:
        # 全局 F9 热键（始终吞掉，作为录制开关）
        if vk == VK_F9:
            self.hotkeyF9.emit()
            return True

        if vk == VK_RETURN:
            return self._finalize()

        cfg = self._scan_cfg()
        if not cfg.get("enabled", True):
            return False

        ch = self._vk_to_char(vk)
        if ch is None:
            return False

        tick = _kernel32.GetTickCount()
        suppress = False

        if self._buf:
            # 与上一键间隔 < inter_key_ms → 视为扫码枪连发，抑制
            if tick - self._last_tick < int(cfg.get("inter_key_ms", 40)):
                suppress = True

        self._buf.append((ch, tick))
        self._last_tick = tick

        # 缓冲过长则丢弃最旧（防内存无限增长）
        if len(self._buf) > int(cfg.get("max_length", 40)) + 8:
            self._buf.pop(0)

        return suppress

    def _finalize(self) -> bool:
        """Enter 触发：判断缓冲是否为有效扫码。"""
        cfg = self._scan_cfg()
        content = "".join(c for c, _ in self._buf)
        ticks = [t for _, t in self._buf]
        self._buf.clear()

        if not cfg.get("enabled", True):
            return False
        if not content:
            return False

        if not self._is_valid_scan(content, ticks, cfg):
            # 非法内容：提示并忽略（FR-ERR-004）
            log.info("忽略非扫码输入: %r", content)
            return False

        log.info("识别到扫码: %s", content)
        self.scanDetected.emit(content)
        return True  # 吞掉 Enter

    def _is_valid_scan(self, content: str, ticks: list[int], cfg: dict[str, Any]) -> bool:
        min_len = int(cfg.get("min_length", 6))
        max_len = int(cfg.get("max_length", 40))
        prefix = cfg.get("prefix", "") or ""
        suffix = cfg.get("suffix", "") or ""

        if not (min_len <= len(content) <= max_len):
            return False
        if prefix and content.startswith(prefix):
            body = content[len(prefix):]
            return bool(body) and bool(_ALNUM_RE.match(body))
        if suffix and content.endswith(suffix):
            body = content[: len(content) - len(suffix)]
            return bool(body) and bool(_ALNUM_RE.match(body))
        # 无前后缀规则时：纯字母数字 + 击键间隔达标（远快于人手）
        if not _ALNUM_RE.match(content):
            return False
        return self._interval_ok(ticks, cfg)

    def _interval_ok(self, ticks: list[int], cfg: dict[str, Any]) -> bool:
        """检查整串是否在极短时间内连发（比人手快）。"""
        if len(ticks) < 2:
            return False
        inter_key_ms = int(cfg.get("inter_key_ms", 40))
        intervals = [ticks[i] - ticks[i - 1] for i in range(1, len(ticks))]
        # 全部相邻间隔 < 阈值，即整串连发
        return all(0 <= iv < inter_key_ms for iv in intervals)

    # ---- VK 映射 ----
    def _vk_to_char(self, vk: int) -> str | None:
        if 0x30 <= vk <= 0x39:  # 主键盘 0-9
            return chr(vk)
        if 0x60 <= vk <= 0x69:  # 小键盘 0-9
            return chr(vk - 0x60 + 0x30)
        if 0x41 <= vk <= 0x5A:  # A-Z
            shift_down = bool(_user32.GetKeyState(VK_SHIFT) & 0x8000)
            caps = bool(_user32.GetKeyState(VK_CAPITAL) & 0x0001)
            upper = shift_down ^ caps
            c = chr(vk)
            return c if upper else c.lower()
        return None
