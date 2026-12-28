"""Small transactional storage layer: PostgreSQL in production, SQLite locally."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Any


SCHEMA = (
    """CREATE TABLE IF NOT EXISTS workspace (
        id TEXT PRIMARY KEY CHECK(id='main'), name TEXT NOT NULL,
        created_at BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL, instrument TEXT NOT NULL DEFAULT '',
        role TEXT NOT NULL CHECK(role IN ('admin','member')),
        password_hash TEXT NOT NULL, salt TEXT NOT NULL,
        must_change INTEGER NOT NULL DEFAULT 0,
        active INTEGER NOT NULL DEFAULT 1, created_at BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token_hash TEXT PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        expires_at BIGINT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id)",
    """CREATE TABLE IF NOT EXISTS login_attempts (
        attempt_key TEXT PRIMARY KEY, failures INTEGER NOT NULL,
        last_attempt BIGINT NOT NULL, blocked_until BIGINT NOT NULL DEFAULT 0)""",
    """CREATE TABLE IF NOT EXISTS polls (
        id TEXT PRIMARY KEY, title TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '', revision BIGINT NOT NULL DEFAULT 0,
        start_date TEXT NOT NULL, end_date TEXT NOT NULL,
        start_minute INTEGER NOT NULL, end_minute INTEGER NOT NULL,
        created_by TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS availability (
        poll_id TEXT NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        slot_date TEXT NOT NULL, minute INTEGER NOT NULL,
        available INTEGER NOT NULL CHECK(available IN (0,1)),
        PRIMARY KEY(poll_id,user_id,slot_date,minute))""",
    """CREATE TABLE IF NOT EXISTS responses (
        poll_id TEXT NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        updated_at BIGINT NOT NULL, PRIMARY KEY(poll_id,user_id))""",
    """CREATE TABLE IF NOT EXISTS songs (
        id TEXT PRIMARY KEY, title TEXT NOT NULL, artist TEXT NOT NULL,
        reason TEXT NOT NULL, link TEXT NOT NULL DEFAULT '',
        created_by TEXT NOT NULL REFERENCES users(id), created_at BIGINT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS ratings (
        song_id TEXT NOT NULL REFERENCES songs(id) ON DELETE CASCADE,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        score INTEGER NOT NULL CHECK(score BETWEEN 1 AND 5),
        reason TEXT NOT NULL, updated_at BIGINT NOT NULL,
        PRIMARY KEY(song_id,user_id))""",
    """CREATE TABLE IF NOT EXISTS notices (
        id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL,
        pinned INTEGER NOT NULL DEFAULT 0,
        created_by TEXT NOT NULL REFERENCES users(id),
        created_at BIGINT NOT NULL, updated_at BIGINT NOT NULL)""",
)


class Transaction:
    def __init__(self, connection: Any, postgres: bool):
        self.connection = connection
        self.postgres = postgres

    def execute(self, query: str, params: tuple = ()):
        return self.connection.execute(query.replace('?', '%s') if self.postgres else query, params)

    def one(self, query: str, params: tuple = ()) -> dict | None:
        row = self.execute(query, params).fetchone()
        return dict(row) if row is not None else None

    def all(self, query: str, params: tuple = ()) -> list[dict]:
        return [dict(row) for row in self.execute(query, params).fetchall()]

    def many(self, query: str, rows: list[tuple]):
        if not rows:
            return
        with_cursor = self.connection.cursor()
        try:
            with_cursor.executemany(query.replace('?', '%s') if self.postgres else query, rows)
        finally:
            with_cursor.close()

    def lock_workspace(self):
        if self.postgres:
            self.execute("SELECT id FROM workspace WHERE id='main' FOR UPDATE")


class Database:
    def __init__(self, *, postgres: dict | str | None = None, sqlite_path: str | Path | None = None):
        if not postgres and not sqlite_path:
            raise ValueError('A PostgreSQL configuration or an explicit local SQLite path is required.')
        self.postgres = postgres
        self.sqlite_path = str(sqlite_path) if sqlite_path else None
        if self.sqlite_path:
            Path(self.sqlite_path).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def transaction(self, *, write: bool = False):
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row
            # A separate, non-exposed schema keeps auth data out of Supabase's Data API.
            options = dict(connect_timeout=10, row_factory=dict_row, prepare_threshold=None, sslmode='require')
            if isinstance(self.postgres, str):
                connection = psycopg.connect(self.postgres, **options)
            else:
                parameters = dict(self.postgres)
                parameters.update(options)
                connection = psycopg.connect(**parameters)
        else:
            connection = sqlite3.connect(self.sqlite_path, timeout=20)
            connection.row_factory = sqlite3.Row
            connection.execute('PRAGMA foreign_keys=ON')
            connection.execute('PRAGMA busy_timeout=20000')
            connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        try:
            if self.postgres:
                connection.execute('SET search_path TO backstage, pg_catalog')
            yield Transaction(connection, bool(self.postgres))
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self):
        with self.transaction(write=True) as tx:
            if self.postgres:
                tx.execute('SELECT pg_advisory_xact_lock(752098381)')
                tx.execute('CREATE SCHEMA IF NOT EXISTS backstage')
                tx.execute('REVOKE ALL ON SCHEMA backstage FROM PUBLIC')
                # Supabase roles exist there, but not on every PostgreSQL installation.
                for role in ('anon', 'authenticated'):
                    if tx.one('SELECT rolname FROM pg_roles WHERE rolname=?', (role,)):
                        tx.execute(f'REVOKE ALL ON SCHEMA backstage FROM {role}')
            for statement in SCHEMA:
                tx.execute(statement)
            # Additive, repeatable upgrade for databases created before descriptions
            # and revision checks existed. Existing polls and responses stay intact.
            if self.postgres:
                columns = {row['column_name'] for row in tx.all(
                    "SELECT column_name FROM information_schema.columns WHERE table_schema='backstage' AND table_name='polls'")}
            else:
                columns = {row['name'] for row in tx.all('PRAGMA table_info(polls)')}
            if 'description' not in columns:
                tx.execute("ALTER TABLE polls ADD COLUMN description TEXT NOT NULL DEFAULT ''")
            if 'revision' not in columns:
                tx.execute('ALTER TABLE polls ADD COLUMN revision BIGINT NOT NULL DEFAULT 0')
            if self.postgres:
                tx.execute('REVOKE ALL ON ALL TABLES IN SCHEMA backstage FROM PUBLIC')
                for role in ('anon', 'authenticated'):
                    if tx.one('SELECT rolname FROM pg_roles WHERE rolname=?', (role,)):
                        tx.execute(f'REVOKE ALL ON ALL TABLES IN SCHEMA backstage FROM {role}')

