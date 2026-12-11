"""Alembic environment supporting legacy, modern, and metadata databases."""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context

from src.database.connection import DatabaseManager
from src.database.models import LegacyBase, MetadataBase, ModernBase

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

_TARGETS = {
    "legacy": ("legacy_engine", LegacyBase.metadata, "alembic_version_legacy"),
    "modern": ("modern_engine", ModernBase.metadata, "alembic_version_modern"),
    "metadata": ("metadata_engine", MetadataBase.metadata, "alembic_version_metadata"),
}


def _selected_targets() -> list[str]:
    x_args = context.get_x_argument(as_dictionary=True)
    selected = x_args.get("target", "all")
    if selected == "all":
        return ["legacy", "modern", "metadata"]
    if selected not in _TARGETS:
        raise ValueError(f"Unsupported Alembic target '{selected}'. Expected one of legacy, modern, metadata, all.")
    return [selected]


def run_migrations_offline() -> None:
    db_manager = DatabaseManager()
    try:
        url_map = {
            "legacy": db_manager.legacy_url,
            "modern": db_manager.modern_url,
            "metadata": db_manager.metadata_url,
        }
        for name in _selected_targets():
            _, metadata, version_table = _TARGETS[name]
            context.configure(
                url=url_map[name],
                target_metadata=metadata,
                literal_binds=True,
                version_table=version_table,
                tag=name,
                dialect_opts={"paramstyle": "named"},
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        db_manager.dispose()


def run_migrations_online() -> None:
    db_manager = DatabaseManager()
    try:
        for name in _selected_targets():
            engine_attr, metadata, version_table = _TARGETS[name]
            connectable = getattr(db_manager, engine_attr)
            with connectable.connect() as connection:
                context.configure(
                    connection=connection,
                    target_metadata=metadata,
                    version_table=version_table,
                    tag=name,
                )
                with context.begin_transaction():
                    context.run_migrations()
    finally:
        db_manager.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
