"""历史记录对话框：列表 + 搜索 + 回放 + 打开目录 + 导出 CSV + 删除。"""
from __future__ import annotations

import os
import subprocess
from typing import Any

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDateEdit,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from app.history import HistoryStore


class HistoryDialog(QDialog):
    def __init__(self, history: HistoryStore, parent: QWidget | None = None):
        super().__init__(parent)
        self._history = history
        self.setWindowTitle("历史记录")
        self.resize(900, 520)

        self._build()
        self._refresh()

    def _build(self) -> None:
        root = QVBoxLayout(self)

        # 搜索栏
        search = QHBoxLayout()
        search.addWidget(QLabel("单号"))
        self.le_tracking = QLineEdit()
        self.le_tracking.setPlaceholderText("按单号模糊搜索")
        self.le_tracking.setFixedWidth(180)
        search.addWidget(self.le_tracking)

        search.addWidget(QLabel("起始"))
        self.de_from = QDateEdit(QDate.currentDate().addMonths(-1))
        self.de_from.setCalendarPopup(True)
        search.addWidget(self.de_from)

        search.addWidget(QLabel("结束"))
        self.de_to = QDateEdit(QDate.currentDate())
        self.de_to.setCalendarPopup(True)
        search.addWidget(self.de_to)

        btn_search = QPushButton("搜索")
        btn_search.clicked.connect(self._refresh)
        search.addWidget(btn_search)

        btn_all = QPushButton("全部")
        btn_all.clicked.connect(self._clear_and_refresh)
        search.addWidget(btn_all)
        search.addStretch(1)
        root.addLayout(search)

        # 表格
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["单号", "开始时间", "结束时间", "时长(秒)", "大小(MB)", "状态", "文件路径"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(6, QHeaderView.Stretch)
        self.table.doubleClicked.connect(self._play_selected)
        root.addWidget(self.table)

        # 操作栏
        actions = QHBoxLayout()
        btn_play = QPushButton("回放")
        btn_play.clicked.connect(self._play_selected)
        btn_folder = QPushButton("打开所在目录")
        btn_folder.clicked.connect(self._open_folder)
        btn_export = QPushButton("导出 CSV")
        btn_export.clicked.connect(self._export_csv)
        btn_delete = QPushButton("删除记录")
        btn_delete.setObjectName("danger")
        btn_delete.clicked.connect(self._delete_selected)
        actions.addWidget(btn_play)
        actions.addWidget(btn_folder)
        actions.addWidget(btn_export)
        actions.addStretch(1)
        actions.addWidget(btn_delete)
        root.addLayout(actions)

    # ---- 数据 ----
    def _refresh(self) -> None:
        tracking = self.le_tracking.text().strip()
        date_from = self.de_from.date().toString("yyyy-MM-dd")
        date_to = self.de_to.date().toString("yyyy-MM-dd")
        rows = self._history.search(tracking, date_from, date_to)
        self._populate(rows)

    def _clear_and_refresh(self) -> None:
        self.le_tracking.clear()
        self.de_from.setDate(QDate.currentDate().addYears(-10))
        self.de_to.setDate(QDate.currentDate())
        self._refresh()

    def _populate(self, rows: list[dict[str, Any]]) -> None:
        self.table.setRowCount(0)
        for r in rows:
            row = self.table.rowCount()
            self.table.insertRow(row)
            values = [
                r["tracking_no"],
                r["start_time"],
                r["end_time"],
                f"{r['duration_sec']:.0f}",
                f"{r['file_size_mb']:.1f}" if r["file_size_mb"] is not None else "",
                r["status"],
                r["file_path"],
            ]
            for col, val in enumerate(values):
                item = QTableWidgetItem(str(val))
                if col == 0:
                    item.setData(Qt.UserRole, int(r["id"]))
                if col == 6:
                    item.setToolTip(str(val))
                self.table.setItem(row, col, item)

    def _selected_path(self) -> str | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 6)
        return item.text() if item else None

    def _selected_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        if item is None:
            return None
        return item.data(Qt.UserRole)

    # ---- 操作 ----
    def _play_selected(self) -> None:
        path = self._selected_path()
        if not path:
            QMessageBox.information(self, "回放", "请先选择一条记录")
            return
        if not os.path.exists(path):
            QMessageBox.warning(self, "回放", "文件不存在：\n" + path)
            return
        try:
            os.startfile(path)  # noqa: S606
        except OSError as exc:
            QMessageBox.warning(self, "回放", f"打开失败：{exc}")

    def _open_folder(self) -> None:
        path = self._selected_path()
        if not path:
            QMessageBox.information(self, "打开目录", "请先选择一条记录")
            return
        folder = os.path.dirname(path)
        if os.path.isdir(folder):
            subprocess.Popen(f'explorer /select,"{path}"')
        else:
            QMessageBox.warning(self, "打开目录", "目录不存在：\n" + folder)

    def _export_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出 CSV", "records.csv", "CSV 文件 (*.csv)")
        if not path:
            return
        try:
            n = self._history.export_csv(path)
            QMessageBox.information(self, "导出", f"已导出 {n} 条记录到：\n{path}")
        except OSError as exc:
            QMessageBox.warning(self, "导出", f"导出失败：{exc}")

    def _delete_selected(self) -> None:
        rid = self._selected_id()
        if rid is None:
            QMessageBox.information(self, "删除", "请先选择一条记录")
            return
        ret = QMessageBox.question(self, "删除", "确定删除这条历史记录？（不删除录像文件）")
        if ret == QMessageBox.Yes:
            self._history.delete(rid)
            self._refresh()
