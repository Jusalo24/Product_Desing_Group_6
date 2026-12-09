import pytest
from sqlalchemy import create_engine, inspect, text

from app.database import Base, ensure_account_columns


def test_account_migration_is_idempotent_for_current_schema() -> None:
    engine = create_engine("sqlite://")
    try:
        Base.metadata.create_all(bind=engine)

        ensure_account_columns(engine)
        ensure_account_columns(engine)

        recipe_indexes = {
            index["name"] for index in inspect(engine).get_indexes("recipes")
        }
        source_indexes = {
            index["name"] for index in inspect(engine).get_indexes("recipe_sources")
        }
        assert "ix_recipes_owner_id" in recipe_indexes
        assert "ix_recipe_sources_owner_id" in source_indexes
        assert "uq_recipe_source_owner_provider_external_id" in source_indexes
    finally:
        engine.dispose()


def test_account_migration_rejects_legacy_sqlite_global_source_constraint() -> None:
    engine = create_engine("sqlite://")
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
            connection.execute(text("CREATE TABLE recipes (id INTEGER PRIMARY KEY)"))
            connection.execute(
                text(
                    "CREATE TABLE recipe_sources ("
                    "id INTEGER PRIMARY KEY, recipe_id INTEGER NOT NULL, "
                    "provider VARCHAR(50) NOT NULL, external_id VARCHAR(100) NOT NULL, "
                    "CONSTRAINT uq_recipe_source_provider_external_id "
                    "UNIQUE(provider, external_id))"
                )
            )

        with pytest.raises(RuntimeError, match="only be migrated automatically on PostgreSQL"):
            ensure_account_columns(engine)
    finally:
        engine.dispose()
