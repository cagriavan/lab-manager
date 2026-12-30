"""SQLite persistence for classroom computers, seating map, and logs."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from shared.protocol import utc_now_iso

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "lab_manager.db"


class LabDatabase:
    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS clients (
                    client_id TEXT PRIMARY KEY,
                    hostname TEXT NOT NULL,
                    student_name TEXT DEFAULT '',
                    ip_address TEXT DEFAULT '',
                    mac_address TEXT DEFAULT '',
                    os_info TEXT DEFAULT '',
                    seat_row INTEGER DEFAULT -1,
                    seat_col INTEGER DEFAULT -1,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL,
                    hostname TEXT DEFAULT '',
                    task_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id TEXT NOT NULL,
                    hostname TEXT DEFAULT '',
                    sender TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS attendance (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_name TEXT NOT NULL,
                    client_id TEXT NOT NULL,
                    hostname TEXT DEFAULT '',
                    student_name TEXT NOT NULL,
                    class_name TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS class_chat (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    client_id TEXT NOT NULL,
                    sender_name TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            # Safe migration for v3 / v3.1 columns on existing DBs
            cols = [r["name"] for r in conn.execute("PRAGMA table_info(clients)").fetchall()]
            if "group_name" not in cols:
                conn.execute("ALTER TABLE clients ADD COLUMN group_name TEXT DEFAULT ''")
            if "room_code" not in cols:
                conn.execute("ALTER TABLE clients ADD COLUMN room_code TEXT DEFAULT 'LAB-1'")
            if "is_protected" not in cols:
                conn.execute("ALTER TABLE clients ADD COLUMN is_protected INTEGER DEFAULT 0")
            conn.commit()

    def upsert_client(
        self,
        client_id: str,
        hostname: str,
        ip_address: str = "",
        mac_address: str = "",
        os_info: str = "",
        preferred_seat_number: int | None = None,
        room_code: str = "LAB-1",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._connect() as conn:
            # Remove any stale duplicate record with the same MAC address but a different client_id
            if mac_address and mac_address not in ("00:00:00:00:00:00", ""):
                old_same_mac = conn.execute(
                    "SELECT * FROM clients WHERE mac_address = ? AND client_id != ?",
                    (mac_address, client_id),
                ).fetchall()
                for dup in old_same_mac:
                    conn.execute("DELETE FROM clients WHERE client_id = ?", (dup["client_id"],))

            row = conn.execute(
                "SELECT * FROM clients WHERE client_id = ?", (client_id,)
            ).fetchone()
            if row is None:
                if preferred_seat_number and preferred_seat_number >= 1:
                    idx = preferred_seat_number - 1
                    seat_row = idx // 6
                    seat_col = idx % 6
                else:
                    # Assign next open seat in a 6-column classroom grid
                    count = conn.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
                    seat_row = count // 6
                    seat_col = count % 6
                conn.execute(
                    """
                    INSERT INTO clients (
                        client_id, hostname, ip_address, mac_address, os_info,
                        seat_row, seat_col, room_code, is_protected, first_seen, last_seen
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        client_id,
                        hostname,
                        ip_address,
                        mac_address,
                        os_info,
                        seat_row,
                        seat_col,
                        room_code.strip() or "LAB-1",
                        now,
                        now,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE clients
                    SET hostname = ?, ip_address = ?, mac_address = ?, os_info = ?, last_seen = ?
                    WHERE client_id = ?
                    """,
                    (hostname, ip_address, mac_address, os_info, now, client_id),
                )
            conn.commit()
            updated = conn.execute(
                "SELECT * FROM clients WHERE client_id = ?", (client_id,)
            ).fetchone()
            return dict(updated)

    def update_seat(self, client_id: str, seat_row: int, seat_col: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE clients SET seat_row = ?, seat_col = ? WHERE client_id = ?",
                (seat_row, seat_col, client_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def update_student_name(self, client_id: str, student_name: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE clients SET student_name = ? WHERE client_id = ?",
                (student_name.strip(), client_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def update_group_name(self, client_id: str, group_name: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE clients SET group_name = ? WHERE client_id = ?",
                (group_name.strip(), client_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def update_room_code(self, client_id: str, room_code: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE clients SET room_code = ? WHERE client_id = ?",
                (room_code.strip() or "LAB-1", client_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def update_protected(self, client_id: str, is_protected: bool) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE clients SET is_protected = ? WHERE client_id = ?",
                (1 if is_protected else 0, client_id),
            )
            conn.commit()
            return cur.rowcount > 0

    def delete_client(self, client_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM clients WHERE client_id = ?", (client_id,))
            conn.commit()
            return cur.rowcount > 0

    def list_clients(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM clients ORDER BY seat_row ASC, seat_col ASC, hostname ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def create_task(
        self,
        task_id: str,
        client_id: str,
        hostname: str,
        task_type: str,
        title: str,
        status: str = "queued",
        message: str = "Gönderildi",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks (task_id, client_id, hostname, task_type, title, status, message, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (task_id, client_id, hostname, task_type, title, status, message, now, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            return dict(row)

    def update_task(self, task_id: str, status: str, message: str = "") -> dict[str, Any] | None:
        now = utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE tasks SET status = ?, message = ?, updated_at = ? WHERE task_id = ?",
                (status, message, now, task_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
            return dict(row)

    def list_recent_tasks(self, limit: int = 40) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def add_message(self, client_id: str, hostname: str, sender: str, text: str) -> dict[str, Any]:
        now = utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO messages (client_id, hostname, sender, text, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (client_id, hostname, sender, text, now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row)

    def list_recent_messages(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_message(self, message_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))
            conn.commit()
            return cur.rowcount > 0

    def clear_messages(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM messages")
            conn.commit()
            return cur.rowcount

    def add_attendance(
        self,
        session_name: str,
        client_id: str,
        hostname: str,
        student_name: str,
        class_name: str = "",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO attendance (session_name, client_id, hostname, student_name, class_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (session_name, client_id, hostname, student_name.strip(), class_name.strip(), now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM attendance WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row)

    def list_attendance(self, session_name: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if session_name:
                rows = conn.execute(
                    "SELECT * FROM attendance WHERE session_name = ? ORDER BY id DESC LIMIT ?",
                    (session_name, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM attendance ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            return [dict(r) for r in rows]

    def add_class_chat(self, client_id: str, sender_name: str, text: str) -> dict[str, Any]:
        now = utc_now_iso()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO class_chat (client_id, sender_name, text, created_at) VALUES (?, ?, ?, ?)",
                (client_id, sender_name, text.strip(), now),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM class_chat WHERE id = ?", (cur.lastrowid,)).fetchone()
            return dict(row)

    def list_class_chat(self, limit: int = 80) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM class_chat ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in reversed(rows)]

    def delete_class_chat(self, msg_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM class_chat WHERE id = ?", (msg_id,))
            conn.commit()
            return cur.rowcount > 0

    def clear_class_chat(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM class_chat")
            conn.commit()
            return cur.rowcount
