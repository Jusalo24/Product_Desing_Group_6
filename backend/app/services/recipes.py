from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app import models


def delete_recipe_record(db: Session, recipe: models.Recipe) -> None:
    run_ids = select(models.NutritionCalculationRun.id).where(
        models.NutritionCalculationRun.recipe_id == recipe.id
    )
    db.execute(delete(models.NutritionFact).where(models.NutritionFact.recipe_id == recipe.id))
    db.execute(
        delete(models.NutritionCalculationItem).where(
            models.NutritionCalculationItem.run_id.in_(run_ids)
        )
    )
    db.execute(
        delete(models.NutritionIngredientResult).where(
            models.NutritionIngredientResult.run_id.in_(run_ids)
        )
    )
    db.execute(
        delete(models.NutritionCalculationRun).where(
            models.NutritionCalculationRun.recipe_id == recipe.id
        )
    )
    db.delete(recipe)


def transfer_guest_recipes(db: Session, guest_id: int, user_id: int) -> None:
    guest_recipes = db.scalars(
        select(models.Recipe)
        .where(models.Recipe.owner_id == guest_id)
        .options(selectinload(models.Recipe.source))
    ).all()
    for recipe in guest_recipes:
        source = recipe.source
        if source is not None:
            duplicate = db.scalar(
                select(models.Recipe)
                .join(models.RecipeSource)
                .where(
                    models.Recipe.owner_id == user_id,
                    models.RecipeSource.owner_id == user_id,
                    models.RecipeSource.provider == source.provider,
                    models.RecipeSource.external_id == source.external_id,
                )
            )
            if duplicate is not None:
                delete_recipe_record(db, recipe)
                continue
            source.owner_id = user_id
        recipe.owner_id = user_id
