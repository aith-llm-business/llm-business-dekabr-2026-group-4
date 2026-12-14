"""Хранение заявок в SQLite. Путь к базе: переменная окружения APP_DB (по умолчанию instance/app.db)."""
import json
import os
import sqlite3
from datetime import datetime, timezone


def _db():
    path = os.environ.get("APP_DB", "instance/app.db")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute(
        """CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            status TEXT NOT NULL,
            messages TEXT NOT NULL,
            fields TEXT NOT NULL,
            confirmed_by TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL)"""
    )
    return con


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row(r):
    return {
        "id": r["id"], "status": r["status"], "messages": json.loads(r["messages"]),
        "fields": json.loads(r["fields"]), "confirmed_by": r["confirmed_by"],
        "created_at": r["created_at"], "updated_at": r["updated_at"],
    }


def create(messages, fields) -> dict:
    with _db() as con:
        cur = con.execute(
            "INSERT INTO applications(status, messages, fields, created_at, updated_at) VALUES (?,?,?,?,?)",
            ("draft", json.dumps(messages, ensure_ascii=False), json.dumps(fields, ensure_ascii=False), _now(), _now()),
        )
        new_id = cur.lastrowid
    return get(new_id)


def get(app_id: int):
    with _db() as con:
        r = con.execute("SELECT * FROM applications WHERE id=?", (app_id,)).fetchone()
        return _row(r) if r else None


def list_all() -> list:
    with _db() as con:
        return [_row(r) for r in con.execute("SELECT * FROM applications ORDER BY id DESC")]


def submit(app_id: int, fields: dict, confirmed_by: str) -> dict:
    with _db() as con:
        con.execute(
            "UPDATE applications SET status='submitted', fields=?, confirmed_by=?, updated_at=? WHERE id=?",
            (json.dumps(fields, ensure_ascii=False), confirmed_by, _now(), app_id),
        )
    return get(app_id)
