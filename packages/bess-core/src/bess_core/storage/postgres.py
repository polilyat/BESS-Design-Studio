"""Isolate each project's existing engineering tables in its own schema."""

from __future__ import annotations

from contextlib import closing, contextmanager
from hashlib import sha256
from uuid import UUID


def advisory_key(schema: str, resource: str) -> int:
    digest = sha256(f"bess:engineering:{schema}:{resource}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def mapping_row(cursor):
    # Repository callers use both named access and positional unpacking on a shared connection.
    columns = {field.name: index for index, field in enumerate(cursor.description or ())}

    class Row(tuple):
        def __getitem__(self, key):
            return super().__getitem__(columns[key] if isinstance(key, str) else key)

    return Row


class ProjectConnection:
    def __init__(self, connection, schema: str) -> None:
        self._connection = connection
        self.schema = schema

    def execute(self, statement: str, params=()):
        return self._connection.execute(statement.replace("?", "%s"), params)

    def executemany(self, statement: str, params) -> None:
        with self._connection.cursor() as cursor:
            cursor.executemany(statement.replace("?", "%s"), params)

    def begin(self, *, write: bool) -> None:
        mode = "ISOLATION LEVEL READ COMMITTED" if write else "ISOLATION LEVEL REPEATABLE READ READ ONLY"
        command = "BEGIN" if self._connection.autocommit else "SET TRANSACTION"
        self.execute(f"{command} {mode}")
        if write:
            self.execute("SELECT pg_advisory_xact_lock(?)", (advisory_key(self.schema, "write"),))

    def commit(self) -> None:
        if self._connection.autocommit:
            self._connection.execute("COMMIT")
        else:
            self._connection.commit()

    def rollback(self) -> None:
        if self._connection.autocommit:
            self._connection.execute("ROLLBACK")
        else:
            self._connection.rollback()

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> ProjectConnection:
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        if exc_type is None:
            self.commit()
        else:
            self.rollback()


class ProjectDatabase:
    def __init__(self, dsn: str, project_id: str | UUID) -> None:
        self._dsn = dsn
        self.project_id = UUID(str(project_id))
        self.schema = f"project_{self.project_id.hex}"

    def _open(self):
        import psycopg

        return psycopg.connect(self._dsn, autocommit=True, connect_timeout=5)

    def ensure_schema(self) -> None:
        from psycopg import sql

        with self._open() as conn, conn.transaction():
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (advisory_key(self.schema, "write"),))
            conn.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(self.schema)))

    def connect(self, *, mapping: bool = False, autocommit: bool = False) -> ProjectConnection:
        from psycopg import sql

        conn = self._open()
        try:
            conn.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(self.schema)))
            if mapping:
                conn.row_factory = mapping_row
            conn.autocommit = autocommit
        except BaseException:
            conn.close()
            raise
        return ProjectConnection(conn, self.schema)

    @contextmanager
    def in_transaction(self, conn, *, write: bool = False):
        """Use engineering tables from an already open Studio transaction."""
        from psycopg import sql

        if write:
            conn.execute("SELECT pg_advisory_xact_lock(%s)", (advisory_key(self.schema, "write"),))
        cursor = conn.cursor(row_factory=mapping_row)
        try:
            cursor.execute(sql.SQL("SET LOCAL search_path TO {}").format(sql.Identifier(self.schema)))
            yield ProjectConnection(cursor, self.schema)
        finally:
            cursor.close()
            if conn.info.transaction_status.name != "INERROR":
                conn.execute("SET LOCAL search_path TO bess_studio,public")

    @contextmanager
    def try_worker_lock(self, resource: str):
        with closing(self.connect(autocommit=True)) as conn:
            key = advisory_key(self.schema, f"worker:{resource}")
            (held,) = conn.execute("SELECT pg_try_advisory_lock(?)", (key,)).fetchone()
            yield held
