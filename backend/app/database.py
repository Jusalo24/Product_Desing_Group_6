from collections.abc import Generator
import logging

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

logger = logging.getLogger(__name__)
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: one DB session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_fineli_classification_columns(db_engine=engine) -> None:
    """Add classification columns to databases created before this feature."""
    existing = {
        column["name"] for column in inspect(db_engine).get_columns("fineli_foods")
    }
    columns = {
        "food_type": "VARCHAR(100)",
        "process": "VARCHAR(100)",
        "ingredient_class": "VARCHAR(100)",
    }
    missing = [
        (name, definition)
        for name, definition in columns.items()
        if name not in existing
    ]
    if not missing:
        return
    with db_engine.begin() as connection:
        for name, definition in missing:
            connection.execute(
                text(f"ALTER TABLE fineli_foods ADD COLUMN {name} {definition}")
            )


def ensure_recipe_source_columns(db_engine=engine) -> None:
    """Add provenance columns to databases created before recipe imports."""
    existing = {
        column["name"] for column in inspect(db_engine).get_columns("recipe_sources")
    }
    columns = {
        "provider_url": "VARCHAR(1000)",
        "image_url": "VARCHAR(1000)",
        "extra_data": "JSON",
    }
    missing = [
        (name, definition)
        for name, definition in columns.items()
        if name not in existing
    ]
    if not missing:
        return
    with db_engine.begin() as connection:
        for name, definition in missing:
            connection.execute(
                text(f"ALTER TABLE recipe_sources ADD COLUMN {name} {definition}")
            )
        if any(name == "extra_data" for name, _ in missing):
            connection.execute(
                text("UPDATE recipe_sources SET extra_data = '{}' WHERE extra_data IS NULL")
            )


def ensure_account_columns(db_engine=engine) -> None:
    """Add ownership columns and owner-scoped import uniqueness to existing databases."""
    inspector = inspect(db_engine)
    if not inspector.has_table("recipes") or not inspector.has_table("recipe_sources"):
        return

    recipe_columns = {column["name"] for column in inspector.get_columns("recipes")}
    source_columns = {
        column["name"] for column in inspector.get_columns("recipe_sources")
    }
    with db_engine.begin() as connection:
        if "owner_id" not in recipe_columns:
            connection.execute(
                text("ALTER TABLE recipes ADD COLUMN owner_id INTEGER REFERENCES users(id)")
            )
        if "owner_id" not in source_columns:
            connection.execute(
                text(
                    "ALTER TABLE recipe_sources "
                    "ADD COLUMN owner_id INTEGER REFERENCES users(id)"
                )
            )

    constraints = inspect(db_engine).get_unique_constraints("recipe_sources")
    old_constraint = next(
        (
            constraint
            for constraint in constraints
            if constraint["name"] == "uq_recipe_source_provider_external_id"
        ),
        None,
    )
    if old_constraint is not None:
        if db_engine.dialect.name != "postgresql":
            raise RuntimeError(
                "The existing recipe source constraint can only be migrated "
                "automatically on PostgreSQL; export and migrate this SQLite "
                "database before enabling account ownership."
            )
        with db_engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE recipe_sources "
                    "DROP CONSTRAINT uq_recipe_source_provider_external_id"
                )
            )

    with db_engine.begin() as connection:
        connection.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS "
                "uq_recipe_source_owner_provider_external_id "
                "ON recipe_sources (owner_id, provider, external_id)"
            )
        )
        connection.execute(
            text("CREATE INDEX IF NOT EXISTS ix_recipes_owner_id ON recipes (owner_id)")
        )
        connection.execute(
            text(
                "CREATE INDEX IF NOT EXISTS ix_recipe_sources_owner_id "
                "ON recipe_sources (owner_id)"
            )
        )


def ensure_recipe_ownership_ready(db_engine=engine) -> None:
    """Prevent serving legacy recipes until an operator has assigned their owner."""
    if not inspect(db_engine).has_table("recipes"):
        return
    with db_engine.connect() as connection:
        unowned = connection.scalar(
            text("SELECT COUNT(*) FROM recipes WHERE owner_id IS NULL")
        )
        unowned_sources = connection.scalar(
            text("SELECT COUNT(*) FROM recipe_sources WHERE owner_id IS NULL")
        )
    if unowned or unowned_sources:
        raise RuntimeError(
            "Recipe ownership migration is incomplete. Set LEGACY_OWNER_EMAIL, "
            "then run `python -m app.scripts.bootstrap_legacy_owner` from backend/."
        )


def ensure_fineli_search_indexes(db_engine=engine) -> None:
    """Create PostgreSQL pg_trgm extension and trigram indexes when available."""
    if db_engine.dialect.name != "postgresql":
        return
    try:
        with db_engine.begin() as connection:
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_fineli_foods_name_en_trgm "
                    "ON fineli_foods USING gin (name_en gin_trgm_ops)"
                )
            )
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_fineli_foods_name_fi_trgm "
                    "ON fineli_foods USING gin (name_fi gin_trgm_ops)"
                )
            )
    except SQLAlchemyError as exc:
        # Non-superuser PostgreSQL roles may not allow CREATE EXTENSION; ILIKE search still works.
        logger.warning(
            "Could not create PostgreSQL trigram search indexes; falling back to ILIKE: %s",
            exc,
        )
        return
