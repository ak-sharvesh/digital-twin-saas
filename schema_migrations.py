"""Small, additive, idempotent migrations for pre-existing Phase 1 schemas."""
from datetime import datetime, timezone

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine


def migrate_user_schema(engine: Engine) -> None:
    """Align existing users columns with the User mapping without data loss.

    The migration derives the missing column type from SQLAlchemy's User table
    metadata. New non-null values are backfilled before NOT NULL is enforced.
    Existing non-null values and all rows are preserved.
    """
    from models import User

    model_columns = {column.name: column for column in User.__table__.columns}
    with engine.begin() as connection:
        inspector = inspect(connection)
        existing_columns = {
            column["name"]: column
            for column in inspector.get_columns(User.__tablename__, schema=User.__table__.schema)
        }
        preparer = engine.dialect.identifier_preparer
        table_name = preparer.quote(User.__tablename__)

        # The current Supabase table is missing `plan`. This generic loop also
        # safely handles any other absent non-primary-key User column.
        for name, column in model_columns.items():
            if name in existing_columns:
                continue
            if column.primary_key:
                raise RuntimeError(f"Cannot add missing primary-key column {name!r} additively")

            sql_type = column.type.compile(dialect=engine.dialect)
            quoted_name = preparer.quote(name)
            # Add nullable first, so an existing populated table remains valid.
            connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {quoted_name} {sql_type}"))

            if not column.nullable:
                default_value = _migration_value(name, column)
                if default_value is None:
                    raise RuntimeError(
                        f"Cannot safely backfill required users.{name}; no migration value is defined"
                    )
                connection.execute(
                    text(f"UPDATE {table_name} SET {quoted_name} = :value WHERE {quoted_name} IS NULL"),
                    {"value": default_value},
                )
                if engine.dialect.name == "postgresql":
                    connection.execute(
                        text(f"ALTER TABLE {table_name} ALTER COLUMN {quoted_name} SET NOT NULL")
                    )

        # created_at exists in the current Supabase schema but was nullable,
        # while the mapped column is NOT NULL. Backfill only any NULL values.
        created_at = model_columns["created_at"]
        if not created_at.nullable and "created_at" in existing_columns and existing_columns["created_at"]["nullable"]:
            connection.execute(
                text(f"UPDATE {table_name} SET {preparer.quote('created_at')} = :value WHERE {preparer.quote('created_at')} IS NULL"),
                {"value": datetime.now(timezone.utc)},
            )
            if engine.dialect.name == "postgresql":
                connection.execute(
                    text(f"ALTER TABLE {table_name} ALTER COLUMN {preparer.quote('created_at')} SET NOT NULL")
                )


def migrate_phase2_schema(engine: Engine) -> None:
    """Run additive Phase 2 migrations after the Phase 1 user alignment."""
    migrate_user_schema(engine)
    migrate_api_key_prefix(engine)


def migrate_api_key_prefix(engine: Engine) -> None:
    """Add an optional key prefix without disturbing existing hashes."""
    from models import ApiKey

    inspector = inspect(engine)
    if ApiKey.__tablename__ not in inspector.get_table_names(schema=ApiKey.__table__.schema):
        return
    columns = {
        column["name"]
        for column in inspector.get_columns(ApiKey.__tablename__, schema=ApiKey.__table__.schema)
    }
    if "key_prefix" in columns:
        return
    preparer = engine.dialect.identifier_preparer
    table_name = preparer.quote(ApiKey.__tablename__)
    column = ApiKey.__table__.c.key_prefix
    sql_type = column.type.compile(dialect=engine.dialect)
    with engine.begin() as connection:
        connection.execute(
            text(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {preparer.quote('key_prefix')} {sql_type}")
        )


def _migration_value(name: str, column):
    """Return a safe backfill for model columns with Python-side defaults."""
    if name == "created_at":
        return datetime.now(timezone.utc)
    default = column.default
    if default is not None and not default.is_callable and not default.is_sequence:
        return default.arg
    if name == "plan":
        return "free"
    if name == "tier":
        return "free"
    return None
