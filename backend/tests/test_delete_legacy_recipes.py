import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.database import Base
from app.models import (
    Ingredient,
    NutritionCalculationItem,
    NutritionCalculationRun,
    NutritionFact,
    NutritionIngredientResult,
    Recipe,
    RecipeSource,
    User,
)
from app.scripts import delete_legacy_recipes as deletion_script


def test_delete_legacy_recipes_removes_only_unowned_recipe_data() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    try:
        with Session(engine) as db:
            owner = User(account_type="registered", email="owner@example.com")
            db.add(owner)
            db.flush()
            legacy_recipe = Recipe(title="Legacy recipe")
            owned_recipe = Recipe(title="Owned recipe", owner_id=owner.id)
            db.add_all([legacy_recipe, owned_recipe])
            db.flush()

            legacy_ingredient = Ingredient(recipe_id=legacy_recipe.id, name="Legacy ingredient")
            owned_ingredient = Ingredient(recipe_id=owned_recipe.id, name="Owned ingredient")
            db.add_all([legacy_ingredient, owned_ingredient])
            db.flush()

            legacy_run = NutritionCalculationRun(
                recipe_id=legacy_recipe.id, status="completed"
            )
            owned_run = NutritionCalculationRun(
                recipe_id=owned_recipe.id, status="completed"
            )
            db.add_all([legacy_run, owned_run])
            db.flush()

            db.add_all(
                [
                    NutritionCalculationItem(
                        run_id=legacy_run.id,
                        ingredient_id=legacy_ingredient.id,
                        source_id="legacy-source",
                        source_name="Legacy source",
                        source_values={},
                        quantity_grams=100,
                    ),
                    NutritionIngredientResult(
                        run_id=legacy_run.id,
                        ingredient_id=legacy_ingredient.id,
                        status="complete",
                    ),
                    NutritionFact(
                        recipe_id=legacy_recipe.id,
                        run_id=legacy_run.id,
                        values={},
                        source={},
                    ),
                    RecipeSource(
                        recipe_id=legacy_recipe.id,
                        provider="test",
                        external_id="legacy",
                        attribution_text="Legacy source",
                    ),
                    RecipeSource(
                        recipe_id=owned_recipe.id,
                        provider="test",
                        external_id="owned",
                        attribution_text="Owned recipe source",
                    ),
                ]
            )
            legacy_recipe_id = legacy_recipe.id
            owned_recipe_id = owned_recipe.id
            db.commit()

        plan = deletion_script.preview_legacy_recipe_deletion(engine)
        assert plan.recipe_ids == (legacy_recipe_id,)
        assert plan.sources == 1
        assert plan.ingredients == 1
        assert plan.nutrition_facts == 1
        assert plan.calculation_runs == 1
        assert plan.calculation_items == 1
        assert plan.ingredient_results == 1
        assert plan.remaining_unowned_sources == 1

        deleted = deletion_script.delete_legacy_recipes(
            engine, expected_recipe_ids=plan.recipe_ids
        )

        assert deleted.remaining_unowned_sources == 1
        with Session(engine) as db:
            assert db.get(Recipe, legacy_recipe_id) is None
            assert db.get(Recipe, owned_recipe_id) is not None
            assert db.scalar(select(func.count()).select_from(Ingredient)) == 1
            assert db.scalar(select(func.count()).select_from(NutritionCalculationRun)) == 1
            assert db.scalar(select(func.count()).select_from(NutritionCalculationItem)) == 0
            assert db.scalar(select(func.count()).select_from(NutritionIngredientResult)) == 0
            assert db.scalar(select(func.count()).select_from(NutritionFact)) == 0
            assert db.scalar(select(func.count()).select_from(RecipeSource)) == 1
    finally:
        engine.dispose()


def test_delete_legacy_recipes_cancellation_keeps_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    try:
        with Session(engine) as db:
            db.add(Recipe(title="Legacy recipe"))
            db.commit()

        monkeypatch.setattr(deletion_script, "engine", engine)
        monkeypatch.setattr("sys.argv", ["delete_legacy_recipes"])
        monkeypatch.setattr("builtins.input", lambda _: "no")

        deletion_script.main()

        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Recipe)) == 1
    finally:
        engine.dispose()


def test_preview_reports_unowned_sources_when_no_legacy_recipes_remain() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    try:
        with Session(engine) as db:
            owner = User(account_type="registered", email="owner@example.com")
            db.add(owner)
            db.flush()
            recipe = Recipe(title="Owned recipe", owner_id=owner.id)
            db.add(recipe)
            db.flush()
            db.add(
                RecipeSource(
                    recipe_id=recipe.id,
                    provider="test",
                    external_id="owned",
                    attribution_text="Owned recipe source",
                )
            )
            db.commit()

        plan = deletion_script.preview_legacy_recipe_deletion(engine)

        assert plan.recipe_ids == ()
        assert plan.remaining_unowned_sources == 1
    finally:
        engine.dispose()
