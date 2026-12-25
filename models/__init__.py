"""Lightweight database layer supporting SQLite (local) and PostgreSQL (Render prod).

Uses Python's built-in `sqlite3` for local development and `psycopg` (v3) when
`DATABASE_URL` points to PostgreSQL. All queries are strictly parameterized.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from flask import Flask, current_app, g


class Database:
    """Flask-bound connection manager for SQLite and PostgreSQL."""

    def __init__(self) -> None:
        self._app: Flask | None = None

    def init_app(self, app: Flask) -> None:
        self._app = app
        app.teardown_appcontext(self.close_conn)

    def uri(self) -> str:
        return str(current_app.config.get("SQLALCHEMY_DATABASE_URI") or current_app.config.get("DATABASE_URL") or "")

    def is_postgres(self) -> bool:
        u = self.uri().lower()
        return u.startswith("postgresql") or u.startswith("postgres://")

    def placeholder(self) -> str:
        return "%s" if self.is_postgres() else "?"

    def get_conn(self):
        conn = g.get("_sssf_db_conn")
        if conn is not None:
            return conn

        raw_uri = self.uri()
        if self.is_postgres():
            import psycopg
            from psycopg.rows import dict_row

            pg_url = raw_uri.replace("postgresql+psycopg://", "postgresql://", 1)
            conn = psycopg.connect(pg_url, row_factory=dict_row, autocommit=False)
        else:
            if raw_uri.startswith("sqlite:///"):
                db_path = raw_uri[len("sqlite:///") :]
            else:
                db_path = raw_uri
            if db_path != ":memory:":
                Path(db_path).parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(db_path, detect_types=sqlite3.PARSE_DECLTYPES)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")

        g._sssf_db_conn = conn
        return conn

    def close_conn(self, _exc: BaseException | None = None) -> None:
        conn = g.pop("_sssf_db_conn", None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _adapt_sql(self, sql: str) -> str:
        if self.is_postgres():
            return sql.replace("?", "%s")
        return sql

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()):
        conn = self.get_conn()
        cur = conn.cursor()
        cur.execute(self._adapt_sql(sql), tuple(params))
        return cur

    def fetchall(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
        cur = self.execute(sql, params)
        rows = cur.fetchall()
        cur.close()
        return [dict(r) for r in rows]

    def fetchone(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
        cur = self.execute(sql, params)
        row = cur.fetchone()
        cur.close()
        return dict(row) if row is not None else None

    def commit(self) -> None:
        conn = g.get("_sssf_db_conn")
        if conn is not None:
            conn.commit()

    def rollback(self) -> None:
        conn = g.get("_sssf_db_conn")
        if conn is not None:
            conn.rollback()


db = Database()

__all__ = ["db", "Database"]
