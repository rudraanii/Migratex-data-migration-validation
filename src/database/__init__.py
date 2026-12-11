"""Database connectivity, ORM models, and source/target adapters for MigrateX."""

from src.database.connection import DatabaseManager, get_db_manager, reset_db_manager
from src.database.models import (
    LegacyAccount,
    LegacyBase,
    LegacyCustomer,
    MetadataBase,
    MigrationBatch,
    MigrationCheckpoint,
    MigrationFailedRecord,
    MigrationJob,
    MigrationSignoff,
    MigrationTargetSnapshot,
    MigrationValidation,
    ModernAccount,
    ModernBase,
    ModernCustomer,
)

__all__ = [
    "DatabaseManager",
    "get_db_manager",
    "reset_db_manager",
    "LegacyBase",
    "ModernBase",
    "MetadataBase",
    "LegacyCustomer",
    "LegacyAccount",
    "ModernCustomer",
    "ModernAccount",
    "MigrationJob",
    "MigrationBatch",
    "MigrationCheckpoint",
    "MigrationFailedRecord",
    "MigrationValidation",
    "MigrationSignoff",
    "MigrationTargetSnapshot",
]
