from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.integrations.fineli.client import ExternalProviderError
from app.integrations.fineli.factory import get_fineli_client
from app.integrations.fineli.local_client import FineliFoodNotFound, LocalFineliClient
from app.integrations.fineli.matching import (
    AUTO_MATCH_CONFIDENCES,
    lookup_mapping,
    lookup_mappings,
    normalize_ingredient_name,
)
from app.integrations.fineli.measure import convert_measure_to_grams
from app.routers.external_recipes import cached_browse_meals, cached_search_meals
from app.routers.recipes import apply_fineli_match_to_ingredient

router = APIRouter(prefix="/meals", tags=["meals"])

PREVIEW_NUTRIENTS = {
    "energy_kcal": "energyKcal",
    "protein_g": "proteinG",
    "carbohydrates_g": "carbohydratesG",
    "fat_g": "fatG",
    "fiber_g": "fiberG",
    "sugars_g": "sugarsG",
    "saturated_fat_g": "saturatedFatG",
    "salt_g": "saltG",
}


def _nutrition_preview(
    meal: dict[str, Any],
    db: Session,
    fineli_client: LocalFineliClient,
    *,
    mappings: dict[str, dict[str, Any]] | None = None,
    foods_cache: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    totals = {field: 0.0 for field in PREVIEW_NUTRIENTS}
    metric_ingredients = {field: 0 for field in PREVIEW_NUTRIENTS}
    total_grams = 0.0
    included = 0
    negligible = 0
    ingredients = meal.get("ingredients", [])
    foods = foods_cache if foods_cache is not None else {}

    for item in ingredients:
        ingredient = models.Ingredient(
            name=item["name"],
            amount=item.get("amount") or "",
        )
        mapping = (
            mappings.get(normalize_ingredient_name(ingredient.name))
            if mappings is not None
            else lookup_mapping(db, ingredient.name)
        )
        if (
            mapping
            and mapping.get("fineli_id")
            and mapping.get("confidence") in AUTO_MATCH_CONFIDENCES
        ):
            food_id = str(mapping["fineli_id"])
            try:
                food = foods.get(food_id)
                if food is None:
                    food = fineli_client.get_food(food_id)
                    foods[food_id] = food
            except FineliFoodNotFound:
                food = None

            if food is not None:
                apply_fineli_match_to_ingredient(
                    ingredient, food, db, mapping=mapping
                )

        if ingredient.conversion_status == "negligible":
            negligible += 1
            continue
        if not ingredient.fineli_id or ingredient.quantity is None:
            parsed_measure = convert_measure_to_grams(ingredient.amount, [])
            if parsed_measure is not None and parsed_measure.status == "negligible":
                negligible += 1
            continue
        if ingredient.unit not in {"g", "kg"}:
            continue

        food = foods.get(ingredient.fineli_id)
        if food is None:
            try:
                food = fineli_client.get_food(ingredient.fineli_id)
                foods[ingredient.fineli_id] = food
            except FineliFoodNotFound:
                continue

        grams = float(ingredient.quantity) * (1000 if ingredient.unit == "kg" else 1)
        nutrients = food.get("nutrients_per_100g", {})
        values = {field: nutrients.get(field) for field in PREVIEW_NUTRIENTS}
        contributed = False
        for field, value in values.items():
            if value is not None:
                totals[field] += float(value) * grams / 100
                metric_ingredients[field] += 1
                contributed = True
        if contributed:
            total_grams += grams
        if values["energy_kcal"] is not None and values["protein_g"] is not None:
            included += 1

    total_ingredients = len(ingredients)
    measurable = total_ingredients - negligible
    ratio = included / measurable if measurable else 0
    complete = measurable > 0 and included == measurable
    has_estimate = any(
        metric_ingredients[field] for field in ("energy_kcal", "protein_g")
    )
    return {
        **{
            response_field: totals[field] if metric_ingredients[field] else None
            for field, response_field in PREVIEW_NUTRIENTS.items()
        },
        "totalGrams": round(total_grams, 2) if total_grams > 0 else None,
        "completeFor": {
            response_field: measurable > 0
            and metric_ingredients[field] == measurable
            for field, response_field in PREVIEW_NUTRIENTS.items()
        },
        "coverage": {
            "total_ingredients": total_ingredients,
            "included_ingredients": included,
            "negligible_ingredients": negligible,
            "ratio": ratio,
        },
        "status": "complete" if complete else "partial" if has_estimate else "unavailable",
    }


def _format_meal_results(meals: list[dict[str, Any]], db: Session) -> list[dict[str, Any]]:
    all_ingredient_names = [
        ingredient["name"]
        for meal in meals
        for ingredient in meal.get("ingredients", [])
    ]
    mappings_by_key = lookup_mappings(db, all_ingredient_names)
    foods_cache: dict[str, dict[str, Any]] = {}
    fineli_client = get_fineli_client(db)
    try:
        return [
            {
                "id": meal["external_id"],
                "name": meal["name"],
                "category": meal["category"],
                "area": meal["area"],
                "instructions": meal["instructions"],
                "imageUrl": meal["thumbnail_url"],
                "tags": meal["tags"],
                "youtubeUrl": meal["youtube_url"],
                "sourceUrl": meal["source_url"],
                "creativeCommonsConfirmed": meal["creative_commons_confirmed"],
                "ingredients": [
                    {
                        "name": ingredient["name"],
                        "measure": ingredient["amount"] or None,
                    }
                    for ingredient in meal["ingredients"]
                ],
                "nutritionPreview": _nutrition_preview(
                    meal,
                    db,
                    fineli_client,
                    mappings=mappings_by_key,
                    foods_cache=foods_cache,
                ),
            }
            for meal in meals
        ]
    finally:
        fineli_client.close()


@router.get("/search", response_model=list[schemas.MealSearchResult])
def search_meals(
    q: str = Query(min_length=1, max_length=100),
    db: Session = Depends(get_db),
):
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Search query cannot be blank")

    try:
        meals = cached_search_meals(db, query)
    except ExternalProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "external_provider_unavailable", "message": "External recipe provider unavailable"},
        ) from exc

    return _format_meal_results(meals, db)


@router.get("/browse", response_model=list[schemas.MealSearchResult])
def browse_meals(
    letter: str = Query(default="a", min_length=1, max_length=1, pattern="^[a-zA-Z]$"),
    db: Session = Depends(get_db),
):
    try:
        meals = cached_browse_meals(db, letter)
    except ExternalProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "external_provider_unavailable", "message": "External recipe provider unavailable"},
        ) from exc

    return _format_meal_results(meals, db)
