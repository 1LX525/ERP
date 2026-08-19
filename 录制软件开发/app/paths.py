"""运行期路径解析：区分源码运行与 PyInstaller 打包运行。"""
from __future__ import annotations

import os
import sys


def base_dir() -> str:
    """应用数据根目录。

    - 源码运行：项目根目录（main.py 所在目录）。
    - PyInstaller 打包运行：可执行文件所在目录（单文件模式下 ``__file__`` 指向
      临时解压目录 ``_MEIPASS``，会在退出时被删除，不能用来存放用户数据）。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def resource_dir() -> str:
    """打包后的内置资源目录（源码运行等同项目根目录）。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", base_dir())
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
