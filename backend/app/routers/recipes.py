from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app import models, schemas
from app.auth import AuthContext, get_current_identity, verify_csrf_dependency
from app.database import get_db
from app.integrations.fineli.factory import get_fineli_client
from app.integrations.fineli.local_client import FineliFoodNotFound
from app.integrations.fineli.matching import (
    AUTO_MATCH_CONFIDENCES,
    is_exact_basic_food_match,
    lookup_mapping,
    normalize_ingredient_name,
)
from app.integrations.fineli.measure import convert_measure_to_grams
from app.services.recipes import delete_recipe_record

router = APIRouter(prefix="/recipes", tags=["recipes"])


def _invalidate_nutrition_cache(recipe_id: int, db: Session) -> None:
    active_fact = db.scalar(
        select(models.NutritionFact).where(models.NutritionFact.recipe_id == recipe_id)
    )
    if active_fact is not None:
        db.delete(active_fact)
    active_runs = db.scalars(
        select(models.NutritionCalculationRun).where(
            models.NutritionCalculationRun.recipe_id == recipe_id,
            models.NutritionCalculationRun.is_active.is_(True),
        )
    ).all()
    for run in active_runs:
        run.is_active = False


_UNSET_MAPPING = object()


def apply_fineli_match_to_ingredient(
    ingredient: models.Ingredient,
    food: dict,
    db: Session,
    *,
    quantity: float | None = None,
    unit: str | None = None,
    mapping: dict | None | object = _UNSET_MAPPING,
) -> None:
    """Assign Fineli source metadata and convert ingredient amount into grams."""
    if quantity is not None:
        ingredient.quantity = quantity
        ingredient.unit = unit
        ingredient.conversion_status = "exact"
    elif ingredient.fineli_id != food["id"] or ingredient.quantity is None:
        resolved_mapping = (
            lookup_mapping(db, ingredient.name)
            if mapping is _UNSET_MAPPING
            else mapping
        )
        default_weight = (
            resolved_mapping.get("default_weight_g")
            if isinstance(resolved_mapping, dict)
            else None
        )
        conversion = convert_measure_to_grams(
            ingredient.amount,
            food.get("units", []),
            default_weight_g=default_weight,
            ingredient_name=ingredient.name,
        )
        if conversion is None:
            ingredient.quantity = None
            ingredient.unit = None
            ingredient.conversion_status = "unknown"
        elif conversion.status == "negligible" or conversion.grams is None:
            ingredient.quantity = None
            ingredient.unit = None
            ingredient.conversion_status = "negligible"
        else:
            ingredient.quantity = conversion.grams
            ingredient.unit = "g"
            ingredient.conversion_status = conversion.status
    elif ingredient.unit in {"g", "kg"} and ingredient.conversion_status not in {"exact", "estimated"}:
        ingredient.conversion_status = "exact"

    ingredient.fineli_id = food["id"]
    ingredient.fineli_name = food["name"]


def _owned_recipe(recipe_id: int, owner_id: int, db: Session) -> models.Recipe:
    recipe = db.scalar(
        select(models.Recipe).where(
            models.Recipe.id == recipe_id,
            models.Recipe.owner_id == owner_id,
        )
    )
    if recipe is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Recipe not found")
    return recipe


@router.get("", response_model=list[schemas.RecipeRead])
def list_recipes(
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    stmt = (
        select(models.Recipe)
        .where(models.Recipe.owner_id == identity.user.id)
        .options(
            selectinload(models.Recipe.ingredients),
            selectinload(models.Recipe.source),
        )
        .order_by(models.Recipe.created_at.desc())
    )
    recipes = list(db.scalars(stmt).all())
    if not recipes:
        return recipes
    recipe_ids = [recipe.id for recipe in recipes]
    summary_rows = db.execute(
        select(
            models.NutritionFact.recipe_id,
            models.NutritionFact.values,
            models.NutritionCalculationRun.status,
        )
        .join(
            models.NutritionCalculationRun,
            models.NutritionCalculationRun.id == models.NutritionFact.run_id,
        )
        .where(models.NutritionFact.recipe_id.in_(recipe_ids))
    ).all()
    summaries = {
        recipe_id: schemas.RecipeNutritionSummary(
            energy_kcal=values.get("energy_kcal") if isinstance(values, dict) else None,
            protein_g=values.get("protein_g") if isinstance(values, dict) else None,
            status=run_status,
        )
        for recipe_id, values, run_status in summary_rows
    }
    for recipe in recipes:
        setattr(recipe, "nutrition_summary", summaries.get(recipe.id))
    return recipes


@router.get("/{recipe_id}", response_model=schemas.RecipeRead)
def get_recipe(
    recipe_id: int,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    return _owned_recipe(recipe_id, identity.user.id, db)


@router.post(
    "",
    response_model=schemas.RecipeRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_csrf_dependency)],
)
def create_recipe(
    payload: schemas.RecipeCreate,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    for ingredient in payload.ingredients:
        if (ingredient.quantity is None) != (ingredient.unit is None):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Quantity and unit must be provided together",
            )
    data = payload.model_dump(exclude={"ingredients"})
    recipe = models.Recipe(**data, owner_id=identity.user.id)
    ingredient_models: list[models.Ingredient] = []
    has_fineli_ids = any(i.fineli_id for i in payload.ingredients)
    client = get_fineli_client(db) if has_fineli_ids else None
    try:
        for i in payload.ingredients:
            ing = models.Ingredient(**i.model_dump())
            if not i.fineli_id:
                ing.conversion_status = "unmatched"
            else:
                food = None
                if client is not None:
                    try:
                        food = client.get_food(i.fineli_id)
                    except FineliFoodNotFound:
                        food = None
                if food is not None:
                    ing.fineli_id = None  # allow apply_fineli_match_to_ingredient to convert when quantity is None
                    apply_fineli_match_to_ingredient(
                        ing,
                        food,
                        db,
                        quantity=i.quantity,
                        unit=i.unit,
                    )
                else:
                    ing.fineli_name = None
                    ing.conversion_status = (
                        "exact"
                        if i.quantity is not None and i.unit in {"g", "kg"}
                        else "unknown"
                    )
            ingredient_models.append(ing)
    finally:
        if client is not None:
            client.close()
    recipe.ingredients = ingredient_models
    db.add(recipe)
    db.commit()
    db.refresh(recipe)
    return recipe


@router.delete(
    "/{recipe_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(verify_csrf_dependency)],
)
def delete_recipe(
    recipe_id: int,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    recipe = _owned_recipe(recipe_id, identity.user.id, db)
    delete_recipe_record(db, recipe)
    db.commit()


@router.put(
    "/{recipe_id}/ingredients",
    response_model=schemas.RecipeRead,
    dependencies=[Depends(verify_csrf_dependency)],
)
def update_ingredients(
    recipe_id: int,
    payload: schemas.RecipeIngredientsUpdate,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    recipe = _owned_recipe(recipe_id, identity.user.id, db)
    if len(payload.ingredients) != len(recipe.ingredients):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Ingredient editing cannot add or remove ingredients",
        )

    client = get_fineli_client(db)
    try:
        for existing, ingredient in zip(recipe.ingredients, payload.ingredients):
            existing.name = ingredient.name
            existing.amount = ingredient.amount
            existing.fineli_id = ingredient.fineli_id

            if not ingredient.fineli_id:
                existing.fineli_name = None
                existing.quantity = None
                existing.unit = None
                existing.conversion_status = "unmatched"
                continue

            food = None
            try:
                food = client.get_food(ingredient.fineli_id)
            except FineliFoodNotFound:
                existing.fineli_name = None

            mapping = lookup_mapping(db, ingredient.name)
            default_weight = mapping.get("default_weight_g") if mapping else None

            if ingredient.quantity is not None and ingredient.unit is not None:
                existing.quantity = ingredient.quantity
                existing.unit = ingredient.unit
                existing.conversion_status = "exact"

                if food is not None:
                    existing.fineli_name = food["name"]
                    conversion = convert_measure_to_grams(
                        ingredient.amount,
                        food.get("units", []),
                        default_weight_g=default_weight,
                        ingredient_name=ingredient.name,
                    )
                    if conversion is not None and conversion.status == "negligible":
                        existing.quantity = None
                        existing.unit = None
                        existing.conversion_status = "negligible"
                    elif conversion is not None and conversion.grams is not None:
                        payload_grams = (
                            ingredient.quantity * 1000
                            if ingredient.unit == "kg"
                            else ingredient.quantity
                        )
                        existing.conversion_status = conversion.status
                        if abs(payload_grams - conversion.grams) > 1e-3:
                            existing.quantity = conversion.grams
                            existing.unit = "g"
            elif food is not None:
                existing.fineli_name = food["name"]
                conversion = convert_measure_to_grams(
                    ingredient.amount,
                    food.get("units", []),
                    default_weight_g=default_weight,
                    ingredient_name=ingredient.name,
                )
                if conversion is None:
                    existing.quantity = None
                    existing.unit = None
                    existing.conversion_status = "unknown"
                elif conversion.status == "negligible" or conversion.grams is None:
                    existing.quantity = None
                    existing.unit = None
                    existing.conversion_status = "negligible"
                else:
                    existing.quantity = conversion.grams
                    existing.unit = "g"
                    existing.conversion_status = conversion.status
            else:
                existing.quantity = None
                existing.unit = None
                existing.conversion_status = "unknown"
    finally:
        client.close()
    _invalidate_nutrition_cache(recipe_id, db)
    db.commit()
    db.refresh(recipe)
    return recipe


@router.put(
    "/{recipe_id}/ingredients/{ingredient_id}/nutrition-source",
    response_model=schemas.IngredientRead,
    dependencies=[Depends(verify_csrf_dependency)],
)
def match_ingredient(
    recipe_id: int,
    ingredient_id: int,
    payload: schemas.IngredientMatch,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    _owned_recipe(recipe_id, identity.user.id, db)
    ingredient = db.scalar(
        select(models.Ingredient).where(
            models.Ingredient.id == ingredient_id,
            models.Ingredient.recipe_id == recipe_id,
        )
    )
    if ingredient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ingredient not found")
    if (payload.quantity is None) != (payload.unit is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Quantity and unit must be provided together",
        )
    client = get_fineli_client(db)
    try:
        try:
            food = client.get_food(payload.fineli_id)
        except FineliFoodNotFound as exc:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                f"Unknown Fineli food id {payload.fineli_id}",
            ) from exc
    finally:
        client.close()

    apply_fineli_match_to_ingredient(
        ingredient,
        food,
        db,
        quantity=payload.quantity,
        unit=payload.unit,
    )
    _invalidate_nutrition_cache(recipe_id, db)
    db.commit()
    db.refresh(ingredient)
    return ingredient


@router.post(
    "/{recipe_id}/ingredients/auto-match",
    response_model=schemas.RecipeRead,
    dependencies=[Depends(verify_csrf_dependency)],
)
def auto_match_ingredients(
    recipe_id: int,
    identity: AuthContext = Depends(get_current_identity),
    db: Session = Depends(get_db),
):
    """Match unmapped ingredients and fill quantities for existing matches when possible."""
    recipe = _owned_recipe(recipe_id, identity.user.id, db)

    client = get_fineli_client(db)
    try:
        changed = False
        for ingredient in recipe.ingredients:
            if ingredient.fineli_id:
                if ingredient.quantity is not None:
                    continue
                try:
                    food = client.get_food(ingredient.fineli_id)
                except FineliFoodNotFound:
                    continue

                previous_state = (
                    ingredient.fineli_name,
                    ingredient.quantity,
                    ingredient.unit,
                    ingredient.conversion_status,
                )
                apply_fineli_match_to_ingredient(ingredient, food, db)
                changed = changed or previous_state != (
                    ingredient.fineli_name,
                    ingredient.quantity,
                    ingredient.unit,
                    ingredient.conversion_status,
                )
                continue
            mapping = lookup_mapping(db, ingredient.name)
            food = None
            if (
                mapping
                and mapping.get("fineli_id")
                and mapping.get("confidence") in AUTO_MATCH_CONFIDENCES
            ):
                try:
                    food = client.get_food(str(mapping["fineli_id"]))
                except FineliFoodNotFound:
                    food = None
            if food is None:
                normalized_query = normalize_ingredient_name(ingredient.name)
                if normalized_query:
                    for candidate in client.search_foods(normalized_query):
                        if is_exact_basic_food_match(candidate, ingredient.name):
                            food = candidate
                            break
            if food is None:
                continue
            apply_fineli_match_to_ingredient(ingredient, food, db)
            changed = True
        if changed:
            _invalidate_nutrition_cache(recipe_id, db)
            db.commit()
            db.refresh(recipe)
        return recipe
    finally:
        client.close()
