"""Database connection and session management for legacy, modern, and metadata DBs."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from src.database.models import LegacyBase, MetadataBase, ModernBase

DEFAULT_DB_DIR = Path("data/db")


def _default_sqlite_url(filename: str) -> str:
    return f"sqlite:///{(DEFAULT_DB_DIR / filename).as_posix()}"


def _configure_sqlite_engine(engine: Engine, is_memory: bool) -> None:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        if not is_memory:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _do_begin(conn) -> None:
        conn.exec_driver_sql("BEGIN")


def normalize_db_url(url: str) -> str:
    """Normalize PostgreSQL URLs to use the installed psycopg v3 driver."""
    stripped = url.strip()
    if stripped.startswith("postgres://"):
        return "postgresql+psycopg://" + stripped[len("postgres://") :]
    if stripped.startswith("postgresql://"):
        return "postgresql+psycopg://" + stripped[len("postgresql://") :]
    return stripped


def _build_engine(url: str) -> Engine:
    normalized_url = normalize_db_url(url)
    is_sqlite = normalized_url.startswith("sqlite")
    if is_sqlite:
        is_memory = normalized_url.endswith(":memory:") or "mode=memory" in normalized_url
        if not is_memory:
            db_file = normalized_url.replace("sqlite:///", "", 1).split("?", 1)[0]
            Path(db_file).parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(
            normalized_url,
            connect_args={"check_same_thread": False, "timeout": 30},
            future=True,
        )
        _configure_sqlite_engine(engine, is_memory=is_memory)
        return engine

    pool_size = int(os.getenv("MIGRATEX_DB_POOL_SIZE") or "5")
    max_overflow = int(os.getenv("MIGRATEX_DB_MAX_OVERFLOW") or "10")
    return create_engine(
        normalized_url,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        future=True,
    )


class DatabaseManager:
    """Manages isolated engines and sessions for legacy_db, modern_db, and metadata_db."""

    def __init__(
        self,
        legacy_url: str | None = None,
        modern_url: str | None = None,
        metadata_url: str | None = None,
    ) -> None:
        shared_url = os.getenv("DATABASE_URL")
        self.legacy_url = normalize_db_url(
            legacy_url
            or os.getenv("MIGRATEX_LEGACY_DB_URL")
            or os.getenv("LEGACY_DB_URL")
            or shared_url
            or _default_sqlite_url("legacy_db.sqlite")
        )
        self.modern_url = normalize_db_url(
            modern_url
            or os.getenv("MIGRATEX_MODERN_DB_URL")
            or os.getenv("MODERN_DB_URL")
            or shared_url
            or _default_sqlite_url("modern_db.sqlite")
        )
        self.metadata_url = normalize_db_url(
            metadata_url
            or os.getenv("MIGRATEX_METADATA_DB_URL")
            or os.getenv("METADATA_DB_URL")
            or shared_url
            or _default_sqlite_url("metadata_db.sqlite")
        )

        self.legacy_engine = _build_engine(self.legacy_url)
        self.modern_engine = _build_engine(self.modern_url)
        self.metadata_engine = _build_engine(self.metadata_url)

        self._legacy_session_factory = sessionmaker(bind=self.legacy_engine, expire_on_commit=False)
        self._modern_session_factory = sessionmaker(bind=self.modern_engine, expire_on_commit=False)
        self._metadata_session_factory = sessionmaker(bind=self.metadata_engine, expire_on_commit=False)

    def create_all_tables(self) -> None:
        """Create schemas across legacy, modern, and metadata databases."""
        LegacyBase.metadata.create_all(self.legacy_engine)
        ModernBase.metadata.create_all(self.modern_engine)
        MetadataBase.metadata.create_all(self.metadata_engine)

    def drop_all_tables(self) -> None:
        """Drop all managed tables (primarily for clean test isolation)."""
        MetadataBase.metadata.drop_all(self.metadata_engine)
        ModernBase.metadata.drop_all(self.modern_engine)
        LegacyBase.metadata.drop_all(self.legacy_engine)

    @contextmanager
    def legacy_session(self) -> Iterator[Session]:
        session = self._legacy_session_factory()
        try:
            yield session
        finally:
            session.close()

    @contextmanager
    def modern_session(self) -> Iterator[Session]:
        session = self._modern_session_factory()
        try:
            yield session
        finally:
            session.close()

    @contextmanager
    def metadata_session(self) -> Iterator[Session]:
        session = self._metadata_session_factory()
        try:
            yield session
        finally:
            session.close()

    def check_health(self) -> dict[str, bool]:
        """Verify connectivity to all three database engines."""
        results: dict[str, bool] = {}
        for name, engine in (
            ("legacy_db", self.legacy_engine),
            ("modern_db", self.modern_engine),
            ("metadata_db", self.metadata_engine),
        ):
            try:
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
                results[name] = True
            except Exception:
                results[name] = False
        return results

    def dispose(self) -> None:
        """Dispose all database connection pools."""
        self.legacy_engine.dispose()
        self.modern_engine.dispose()
        self.metadata_engine.dispose()


_DEFAULT_DB_MANAGER: DatabaseManager | None = None


def get_db_manager() -> DatabaseManager:
    """Return the singleton DatabaseManager initialized from environment settings."""
    global _DEFAULT_DB_MANAGER
    if _DEFAULT_DB_MANAGER is None:
        _DEFAULT_DB_MANAGER = DatabaseManager()
        _DEFAULT_DB_MANAGER.create_all_tables()
    return _DEFAULT_DB_MANAGER


def reset_db_manager(db_manager: DatabaseManager | None = None) -> DatabaseManager:
    """Replace the singleton DatabaseManager (used in tests and custom runners)."""
    global _DEFAULT_DB_MANAGER
    if _DEFAULT_DB_MANAGER is not None:
        _DEFAULT_DB_MANAGER.dispose()
    _DEFAULT_DB_MANAGER = db_manager if db_manager is not None else DatabaseManager()
    _DEFAULT_DB_MANAGER.create_all_tables()
    return _DEFAULT_DB_MANAGER
