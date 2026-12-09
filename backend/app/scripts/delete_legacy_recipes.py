"""Permanently delete recipes that have no owner."""

import argparse
from dataclasses import dataclass, replace

from sqlalchemy import delete, func, inspect, or_, select
from sqlalchemy.engine import Connection, Engine

from app.database import engine
from app.models import (
    Ingredient,
    NutritionCalculationItem,
    NutritionCalculationRun,
    NutritionFact,
    NutritionIngredientResult,
    Recipe,
    RecipeSource,
)


@dataclass(frozen=True)
class DeletionPlan:
    recipe_ids: tuple[int, ...]
    sources: int = 0
    ingredients: int = 0
    nutrition_facts: int = 0
    calculation_runs: int = 0
    calculation_items: int = 0
    ingredient_results: int = 0
    remaining_unowned_sources: int = 0


def _validate_schema(connection: Connection) -> None:
    inspector = inspect(connection)
    if not inspector.has_table(Recipe.__tablename__):
        raise RuntimeError("The recipes table is missing. Run app.scripts.migrate_db first.")

    recipe_columns = {column["name"] for column in inspector.get_columns(Recipe.__tablename__)}
    if "owner_id" not in recipe_columns:
        raise RuntimeError("The recipe ownership schema is missing. Run app.scripts.migrate_db first.")

    source_columns = {
        column["name"] for column in inspector.get_columns(RecipeSource.__tablename__)
    } if inspector.has_table(RecipeSource.__tablename__) else set()
    if "owner_id" not in source_columns:
        raise RuntimeError("The recipe ownership schema is missing. Run app.scripts.migrate_db first.")

    required_tables = {
        Ingredient.__tablename__,
        NutritionCalculationItem.__tablename__,
        NutritionCalculationRun.__tablename__,
        NutritionFact.__tablename__,
        NutritionIngredientResult.__tablename__,
        RecipeSource.__tablename__,
    }
    missing_tables = sorted(table for table in required_tables if not inspector.has_table(table))
    if missing_tables:
        raise RuntimeError(
            "The database schema is incomplete. Run app.scripts.migrate_db first. "
            f"Missing tables: {', '.join(missing_tables)}."
        )


def _build_plan(connection: Connection) -> DeletionPlan:
    _validate_schema(connection)
    recipe_ids = tuple(
        connection.scalars(
            select(Recipe.id)
            .where(Recipe.owner_id.is_(None))
            .order_by(Recipe.id)
        )
    )
    if not recipe_ids:
        remaining_sources = connection.scalar(
            select(func.count())
            .select_from(RecipeSource)
            .where(RecipeSource.owner_id.is_(None))
        )
        return DeletionPlan(
            recipe_ids=(),
            remaining_unowned_sources=remaining_sources,
        )

    ingredient_ids = tuple(
        connection.scalars(
            select(Ingredient.id).where(Ingredient.recipe_id.in_(recipe_ids))
        )
    )
    run_ids = tuple(
        connection.scalars(
            select(NutritionCalculationRun.id).where(
                NutritionCalculationRun.recipe_id.in_(recipe_ids)
            )
        )
    )
    calculation_dependencies = or_(
        NutritionCalculationItem.run_id.in_(run_ids),
        NutritionCalculationItem.ingredient_id.in_(ingredient_ids),
    )
    result_dependencies = or_(
        NutritionIngredientResult.run_id.in_(run_ids),
        NutritionIngredientResult.ingredient_id.in_(ingredient_ids),
    )

    return DeletionPlan(
        recipe_ids=recipe_ids,
        sources=connection.scalar(
            select(func.count())
            .select_from(RecipeSource)
            .where(RecipeSource.recipe_id.in_(recipe_ids))
        ),
        ingredients=len(ingredient_ids),
        nutrition_facts=connection.scalar(
            select(func.count())
            .select_from(NutritionFact)
            .where(NutritionFact.recipe_id.in_(recipe_ids))
        ),
        calculation_runs=len(run_ids),
        calculation_items=connection.scalar(
            select(func.count())
            .select_from(NutritionCalculationItem)
            .where(calculation_dependencies)
        ),
        ingredient_results=connection.scalar(
            select(func.count())
            .select_from(NutritionIngredientResult)
            .where(result_dependencies)
        ),
        remaining_unowned_sources=connection.scalar(
            select(func.count())
            .select_from(RecipeSource)
            .where(
                RecipeSource.owner_id.is_(None),
                RecipeSource.recipe_id.not_in(recipe_ids),
            )
        ),
    )


def preview_legacy_recipe_deletion(db_engine: Engine = engine) -> DeletionPlan:
    with db_engine.connect() as connection:
        return _build_plan(connection)


def delete_legacy_recipes(
    db_engine: Engine = engine,
    expected_recipe_ids: tuple[int, ...] | None = None,
) -> DeletionPlan:
    with db_engine.begin() as connection:
        plan = _build_plan(connection)
        if expected_recipe_ids is not None and plan.recipe_ids != expected_recipe_ids:
            raise RuntimeError(
                "The set of unowned recipes changed after review. No records were deleted; "
                "run the command again to review the updated set."
            )
        if not plan.recipe_ids:
            return plan

        ingredient_ids = tuple(
            connection.scalars(
                select(Ingredient.id).where(Ingredient.recipe_id.in_(plan.recipe_ids))
            )
        )
        run_ids = tuple(
            connection.scalars(
                select(NutritionCalculationRun.id).where(
                    NutritionCalculationRun.recipe_id.in_(plan.recipe_ids)
                )
            )
        )

        connection.execute(
            delete(NutritionCalculationItem).where(
                or_(
                    NutritionCalculationItem.run_id.in_(run_ids),
                    NutritionCalculationItem.ingredient_id.in_(ingredient_ids),
                )
            )
        )
        connection.execute(
            delete(NutritionIngredientResult).where(
                or_(
                    NutritionIngredientResult.run_id.in_(run_ids),
                    NutritionIngredientResult.ingredient_id.in_(ingredient_ids),
                )
            )
        )
        connection.execute(
            delete(NutritionFact).where(NutritionFact.recipe_id.in_(plan.recipe_ids))
        )
        connection.execute(
            delete(RecipeSource).where(RecipeSource.recipe_id.in_(plan.recipe_ids))
        )
        connection.execute(
            delete(NutritionCalculationRun).where(
                NutritionCalculationRun.id.in_(run_ids)
            )
        )
        connection.execute(
            delete(Ingredient).where(Ingredient.id.in_(ingredient_ids))
        )
        deleted = connection.execute(
            delete(Recipe).where(Recipe.id.in_(plan.recipe_ids))
        )
        if deleted.rowcount != len(plan.recipe_ids):
            raise RuntimeError(
                "The number of deleted recipes did not match the reviewed set. "
                "The transaction was rolled back."
            )

        remaining_recipes = connection.scalar(
            select(func.count())
            .select_from(Recipe)
            .where(Recipe.owner_id.is_(None))
        )
        if remaining_recipes:
            raise RuntimeError(
                "Unowned recipes remain after deletion. The transaction was rolled back."
            )
        remaining_sources = connection.scalar(
            select(func.count())
            .select_from(RecipeSource)
            .where(RecipeSource.owner_id.is_(None))
        )
        return replace(plan, remaining_unowned_sources=remaining_sources)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Permanently delete unowned legacy recipes and their dependent data."
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip the interactive confirmation after reviewing the deletion summary.",
    )
    args = parser.parse_args()

    plan = preview_legacy_recipe_deletion()
    if not plan.recipe_ids:
        print("No unowned recipes found; nothing was deleted.")
        if plan.remaining_unowned_sources:
            print(
                f"Warning: {plan.remaining_unowned_sources} source records still have no owner."
            )
        return

    print(f"Unowned recipes: {len(plan.recipe_ids)}")
    print(f"Recipe sources: {plan.sources}")
    print(f"Ingredients: {plan.ingredients}")
    print(f"Nutrition facts: {plan.nutrition_facts}")
    print(f"Nutrition calculation runs: {plan.calculation_runs}")
    print(f"Nutrition calculation items: {plan.calculation_items}")
    print(f"Nutrition ingredient results: {plan.ingredient_results}")
    print("This operation permanently deletes these records.")

    if not args.yes and input("Type DELETE to confirm: ").strip() != "DELETE":
        print("Cancelled; no records were deleted.")
        return

    deleted = delete_legacy_recipes(expected_recipe_ids=plan.recipe_ids)
    print(f"Deleted {len(deleted.recipe_ids)} unowned recipes and their dependent data.")
    if deleted.remaining_unowned_sources:
        print(
            f"Warning: {deleted.remaining_unowned_sources} unowned source records remain "
            "on recipes that were not deleted; the backend may still refuse startup."
        )


if __name__ == "__main__":
    main()
