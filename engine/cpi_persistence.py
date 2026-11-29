"""
Real Local Persistence, JDBC, JMS/DLQ, Externalized Parameters, Deploy State & MPL.
Backed by SQLite (sftp_drop/cpi_local.db) so every operation is physically inspectable.
"""
from __future__ import annotations

from contextlib import contextmanager
import datetime as _dt
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any, Iterator

from . import get_sftp_root

DB_PATH = get_sftp_root() / "cpi_local.db"


@contextmanager
def _conn() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    try:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS data_store (
            store_name TEXT NOT NULL,
            entry_id TEXT NOT NULL,
            payload TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (store_name, entry_id)
        );
        CREATE TABLE IF NOT EXISTS jms_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            queue_name TEXT NOT NULL,
            correlation_id TEXT,
            payload TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'READY',
            retries INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS employees_jdbc (
            id TEXT PRIMARY KEY,
            first_name TEXT,
            dept_code TEXT,
            salary REAL
        );
        CREATE TABLE IF NOT EXISTS mpl_logs (
            msg_guid TEXT PRIMARY KEY,
            iflow_name TEXT NOT NULL,
            status TEXT NOT NULL,
            correlation_id TEXT,
            custom_headers TEXT,
            attachments TEXT,
            error_text TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ext_params (
            param_key TEXT PRIMARY KEY,
            param_val TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS iflow_deployments (
            iflow_name TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
    """)
        cur = con.execute("SELECT COUNT(*) FROM employees_jdbc")
        if cur.fetchone()[0] == 0:
            con.executemany(
                "INSERT INTO employees_jdbc (id, first_name, dept_code, salary) VALUES (?, ?, ?, ?)",
                [("101", "Aarav", "IT", 85000.0), ("102", "Priya", "FIN", 48000.0)],
            )
            con.commit()
        with con:
            yield con
    finally:
        con.close()


# ---------------------------------------------------------------------------
# Data Store (Write, Get, Select, Delete)
# ---------------------------------------------------------------------------

def datastore_write(store_name: str, entry_id: str, payload: str) -> dict[str, Any]:
    now = _dt.datetime.now(_dt.timezone.utc).isoformat()
    with _conn() as con:
        con.execute(
            "INSERT OR REPLACE INTO data_store (store_name, entry_id, payload, created_at) VALUES (?, ?, ?, ?)",
            (store_name, entry_id, payload, now),
        )
    return {"operation": "WRITE", "store": store_name, "entryId": entry_id, "bytes": len(payload.encode("utf-8"))}


def datastore_get(store_name: str, entry_id: str) -> dict[str, Any]:
    with _conn() as con:
        row = con.execute(
            "SELECT entry_id, payload, created_at FROM data_store WHERE store_name=? AND entry_id=?",
            (store_name, entry_id),
        ).fetchone()
    if not row:
        return {"operation": "GET", "store": store_name, "entryId": entry_id, "found": False, "payload": None}
    return {"operation": "GET", "store": store_name, "entryId": entry_id, "found": True, "payload": row["payload"], "created_at": row["created_at"]}


def datastore_select(store_name: str, limit: int = 10) -> dict[str, Any]:
    with _conn() as con:
        rows = con.execute(
            "SELECT entry_id, payload, created_at FROM data_store WHERE store_name=? ORDER BY created_at DESC LIMIT ?",
            (store_name, limit),
        ).fetchall()
    return {"operation": "SELECT", "store": store_name, "count": len(rows), "entries": [dict(r) for r in rows]}


def datastore_delete(store_name: str, entry_id: str) -> dict[str, Any]:
    with _conn() as con:
        cur = con.execute("DELETE FROM data_store WHERE store_name=? AND entry_id=?", (store_name, entry_id))
    return {"operation": "DELETE", "store": store_name, "entryId": entry_id, "deleted": cur.rowcount}


# ---------------------------------------------------------------------------
# Local JDBC Adapter (SQLite)
# ---------------------------------------------------------------------------

def jdbc_execute(sql_query: str) -> dict[str, Any]:
    with _conn() as con:
        cur = con.execute(sql_query)
        if cur.description:
            rows = [dict(r) for r in cur.fetchall()]
            return {"query": sql_query, "rowCount": len(rows), "rows": rows}
        con.commit()
        return {"query": sql_query, "rowCount": cur.rowcount, "status": "EXECUTED"}


# ---------------------------------------------------------------------------
# JMS / AMQP / Kafka Queue & Dead-Letter Queue (DLQ)
# ---------------------------------------------------------------------------

def queue_enqueue(queue_name: str, payload: str, correlation_id: str = "") -> dict[str, Any]:
    now = _dt.datetime.now(_dt.timezone.utc).isoformat()
    with _conn() as con:
        cur = con.execute(
            "INSERT INTO jms_queue (queue_name, correlation_id, payload, status, retries, created_at) VALUES (?, ?, ?, 'READY', 0, ?)",
            (queue_name, correlation_id, payload, now),
        )
    return {"operation": "ENQUEUE", "queue": queue_name, "id": cur.lastrowid, "correlationId": correlation_id}


def queue_dequeue(queue_name: str) -> dict[str, Any]:
    with _conn() as con:
        row = con.execute(
            "SELECT * FROM jms_queue WHERE queue_name=? AND status='READY' ORDER BY id ASC LIMIT 1",
            (queue_name,),
        ).fetchone()
        if not row:
            return {"operation": "DEQUEUE", "queue": queue_name, "empty": True}
        con.execute("UPDATE jms_queue SET status='CONSUMED' WHERE id=?", (row["id"],))
        return {"operation": "DEQUEUE", "queue": queue_name, "empty": False, "message": dict(row)}


def queue_move_to_dlq(queue_name: str, payload: str, reason: str = "Max retries exceeded") -> dict[str, Any]:
    now = _dt.datetime.now(_dt.timezone.utc).isoformat()
    dlq_name = f"{queue_name}.DLQ"
    with _conn() as con:
        cur = con.execute(
            "INSERT INTO jms_queue (queue_name, correlation_id, payload, status, retries, created_at) VALUES (?, ?, ?, 'DEAD_LETTER', 3, ?)",
            (dlq_name, reason, payload, now),
        )
    return {"operation": "DEAD_LETTER", "dlq": dlq_name, "id": cur.lastrowid, "reason": reason}


def queue_reprocess_dlq(queue_name: str) -> dict[str, Any]:
    dlq_name = f"{queue_name}.DLQ"
    with _conn() as con:
        cur = con.execute(
            "UPDATE jms_queue SET queue_name=?, status='READY', retries=0 WHERE queue_name=? AND status='DEAD_LETTER'",
            (queue_name, dlq_name),
        )
    return {"operation": "REPROCESS_DLQ", "from": dlq_name, "to": queue_name, "requeued": cur.rowcount}


def queue_snapshot() -> list[dict[str, Any]]:
    with _conn() as con:
        rows = con.execute("SELECT id, queue_name, correlation_id, status, retries, created_at FROM jms_queue ORDER BY id DESC LIMIT 30").fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Externalized Parameters & Deploy/Undeploy
# ---------------------------------------------------------------------------

def set_ext_params(params: dict[str, Any]) -> dict[str, str]:
    with _conn() as con:
        for k, v in params.items():
            con.execute("INSERT OR REPLACE INTO ext_params (param_key, param_val) VALUES (?, ?)", (str(k), str(v)))
        rows = con.execute("SELECT param_key, param_val FROM ext_params").fetchall()
    return {r["param_key"]: r["param_val"] for r in rows}


def apply_ext_params(text: str, extra: dict[str, Any] | None = None) -> str:
    if extra:
        set_ext_params(extra)
    with _conn() as con:
        rows = con.execute("SELECT param_key, param_val FROM ext_params").fetchall()
    out = text
    for r in rows:
        out = out.replace(f"{{{{{r['param_key']}}}}}", r["param_val"])
    return out


def set_deploy_state(iflow_name: str, state: str) -> dict[str, Any]:
    now = _dt.datetime.now(_dt.timezone.utc).isoformat()
    with _conn() as con:
        con.execute("INSERT OR REPLACE INTO iflow_deployments (iflow_name, status, updated_at) VALUES (?, ?, ?)", (iflow_name, state, now))
        rows = con.execute("SELECT * FROM iflow_deployments").fetchall()
    return {"iflow": iflow_name, "status": state, "all_deployments": [dict(r) for r in rows]}


# ---------------------------------------------------------------------------
# MPL (Message Processing Log)
# ---------------------------------------------------------------------------

def record_mpl(iflow_name: str, status: str, correlation_id: str = "", custom_headers: dict | None = None, attachments: list | None = None, error_text: str = "") -> dict[str, Any]:
    guid = str(uuid.uuid4())
    now = _dt.datetime.now(_dt.timezone.utc).isoformat()
    with _conn() as con:
        con.execute(
            "INSERT INTO mpl_logs (msg_guid, iflow_name, status, correlation_id, custom_headers, attachments, error_text, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (guid, iflow_name, status, correlation_id, json.dumps(custom_headers or {}), json.dumps(attachments or []), error_text, now),
        )
    return {"messageGuid": guid, "iflow": iflow_name, "status": status, "correlationId": correlation_id, "created_at": now}


def list_mpl(limit: int = 20) -> list[dict[str, Any]]:
    with _conn() as con:
        rows = con.execute("SELECT * FROM mpl_logs ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["custom_headers"] = json.loads(d["custom_headers"] or "{}")
        d["attachments"] = json.loads(d["attachments"] or "[]")
        out.append(d)
    return out
