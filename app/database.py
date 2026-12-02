import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from app.config import DATABASE_PATH


@contextmanager
def get_connection():
    connection = sqlite3.connect(DATABASE_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 15000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db():
    """Create tables and migrate existing single-user records safely."""
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1)),
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS uploaded_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                original_name TEXT NOT NULL,
                stored_name TEXT NOT NULL UNIQUE,
                file_type TEXT NOT NULL,
                row_count INTEGER NOT NULL DEFAULT 0,
                column_count INTEGER NOT NULL DEFAULT 0,
                uploaded_at TEXT NOT NULL
            )
            """
        )

        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(uploaded_files)").fetchall()
        }
        if "owner_user_id" not in columns:
            connection.execute(
                "ALTER TABLE uploaded_files ADD COLUMN owner_user_id INTEGER REFERENCES users(id)"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_uploaded_files_owner_id ON uploaded_files(owner_user_id, id DESC)"
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS generated_exports (
                export_id TEXT PRIMARY KEY,
                owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                export_type TEXT NOT NULL CHECK (export_type IN ('cleaned', 'report')),
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_generated_exports_owner ON generated_exports(owner_user_id, export_id)"
        )


def create_user_record(username: str, password_hash: str, is_admin: bool = False) -> int:
    """Create a user. The first account adopts legacy unowned uploads."""
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with get_connection() as connection:
        user_count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        cursor = connection.execute(
            "INSERT INTO users (username, password_hash, is_admin, created_at) VALUES (?, ?, ?, ?)",
            (username, password_hash, int(is_admin), created_at),
        )
        user_id = int(cursor.lastrowid)
        if user_count == 0:
            connection.execute(
                "UPDATE uploaded_files SET owner_user_id = ? WHERE owner_user_id IS NULL",
                (user_id,),
            )
        return user_id


def get_user_by_username(username: str) -> dict | None:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT id, username, password_hash, is_admin, created_at FROM users WHERE username = ? COLLATE NOCASE",
            (username,),
        ).fetchone()
        return dict(row) if row else None


def get_user_by_id(user_id: int) -> dict | None:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT id, username, is_admin, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None


def count_users() -> int:
    with get_connection() as connection:
        return int(connection.execute("SELECT COUNT(*) FROM users").fetchone()[0])


def add_uploaded_file(
    original_name: str,
    stored_name: str,
    file_type: str,
    row_count: int,
    column_count: int,
    uploaded_at: str,
    owner_user_id: int,
) -> int:
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO uploaded_files (
                original_name, stored_name, file_type, row_count,
                column_count, uploaded_at, owner_user_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                original_name,
                stored_name,
                file_type,
                row_count,
                column_count,
                uploaded_at,
                owner_user_id,
            ),
        )
        return int(cursor.lastrowid)


def get_uploaded_files(owner_user_id: int) -> list[dict]:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, original_name, file_type, row_count,
                   column_count, uploaded_at
            FROM uploaded_files
            WHERE owner_user_id = ?
            ORDER BY id DESC
            """,
            (owner_user_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_uploaded_file(file_id: int, owner_user_id: int) -> dict | None:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM uploaded_files WHERE id = ? AND owner_user_id = ?",
            (file_id, owner_user_id),
        ).fetchone()
        return dict(row) if row else None


def add_generated_export(export_id: str, owner_user_id: int, export_type: str) -> None:
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO generated_exports (export_id, owner_user_id, export_type, created_at) VALUES (?, ?, ?, ?)",
            (export_id, owner_user_id, export_type, created_at),
        )


def get_generated_export(export_id: str, owner_user_id: int, export_type: str) -> dict | None:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT export_id, owner_user_id, export_type, created_at FROM generated_exports WHERE export_id = ? AND owner_user_id = ? AND export_type = ?",
            (export_id, owner_user_id, export_type),
        ).fetchone()
        return dict(row) if row else None


def delete_generated_export(export_id: str) -> None:
    with get_connection() as connection:
        connection.execute("DELETE FROM generated_exports WHERE export_id = ?", (export_id,))
