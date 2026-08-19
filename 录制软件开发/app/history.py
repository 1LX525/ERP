"""历史记录：SQLite 读写 / 搜索 / 导出 CSV。"""
from __future__ import annotations

import csv
import os
import sqlite3
import threading
import time
from typing import Any

from app.logger import get_logger

log = get_logger("history")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  tracking_no   TEXT NOT NULL,
  start_time    TEXT NOT NULL,
  end_time      TEXT NOT NULL,
  duration_sec  REAL NOT NULL,
  file_path     TEXT NOT NULL,
  file_size_mb  REAL,
  status        TEXT DEFAULT 'completed'
);
CREATE INDEX IF NOT EXISTS idx_records_tracking ON records(tracking_no);
CREATE INDEX IF NOT EXISTS idx_records_start ON records(start_time);
"""


class HistoryStore:
    """线程安全的 SQLite 历史记录存储。"""

    def __init__(self, db_path: str):
        self._db_path = db_path
        self._lock = threading.Lock()
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(_SCHEMA)

    # ---- 写入 ----
    def add_record(
        self,
        tracking_no: str,
        start_time: str,
        end_time: str,
        duration_sec: float,
        file_path: str,
        file_size_mb: float | None = None,
        status: str = "completed",
    ) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO records (tracking_no, start_time, end_time, duration_sec, "
                "file_path, file_size_mb, status) VALUES (?,?,?,?,?,?,?)",
                (tracking_no, start_time, end_time, duration_sec, file_path, file_size_mb, status),
            )
            return int(cur.lastrowid)

    # ---- 查询 ----
    def search(
        self,
        tracking_no: str = "",
        date_from: str = "",
        date_to: str = "",
        limit: int = 2000,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if tracking_no:
            clauses.append("tracking_no LIKE ?")
            params.append(f"%{tracking_no}%")
        if date_from:
            clauses.append("start_time >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("start_time <= ?")
            params.append(date_to + " 23:59:59")
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM records {where} ORDER BY start_time DESC"
        if limit and limit > 0:
            sql += " LIMIT ?"
            params.append(limit)
        with self._lock, self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def delete(self, record_id: int) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM records WHERE id = ?", (record_id,))

    # ---- 导出 ----
    def export_csv(self, path: str, tracking_no: str = "", date_from: str = "", date_to: str = "") -> int:
        """导出为 CSV，返回导出行数。"""
        rows = self.search(tracking_no, date_from, date_to, limit=0)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(["单号", "开始时间", "结束时间", "时长(秒)", "文件路径", "大小(MB)", "状态"])
            for r in rows:
                writer.writerow(
                    [
                        r["tracking_no"],
                        r["start_time"],
                        r["end_time"],
                        r["duration_sec"],
                        r["file_path"],
                        r["file_size_mb"],
                        r["status"],
                    ]
                )
        log.info("导出 CSV 完成: %s (%d 行)", path, len(rows))
        return len(rows)


def now_str() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")
