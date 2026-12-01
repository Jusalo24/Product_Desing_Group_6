from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app import models, schemas
from app.database import get_db
from app.integrations.fineli.client import ExternalProviderError
from app.integrations.fineli.factory import get_fineli_client
from app.integrations.fineli.local_client import FineliFoodNotFound, LocalFineliClient
from app.integrations.fineli.matching import AUTO_MATCH_CONFIDENCES, lookup_mapping
from app.integrations.fineli.measure import convert_measure_to_grams
from app.integrations.themealdb.client import TheMealDbClient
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
) -> dict[str, Any]:
    totals = {field: 0.0 for field in PREVIEW_NUTRIENTS}
    metric_ingredients = {field: 0 for field in PREVIEW_NUTRIENTS}
    included = 0
    negligible = 0
    ingredients = meal.get("ingredients", [])
    foods: dict[str, dict[str, Any]] = {}

    for item in ingredients:
        ingredient = models.Ingredient(
            name=item["name"],
            amount=item.get("amount") or "",
        )
        mapping = lookup_mapping(db, ingredient.name)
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
                apply_fineli_match_to_ingredient(ingredient, food, db)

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
        for field, value in values.items():
            if value is not None:
                totals[field] += float(value) * grams / 100
                metric_ingredients[field] += 1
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


@router.get("/search", response_model=list[schemas.MealSearchResult])
def search_meals(
    q: str = Query(min_length=1, max_length=100),
    db: Session = Depends(get_db),
):
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Search query cannot be blank")

    client = TheMealDbClient()
    try:
        meals = client.search(query)
    except ExternalProviderError as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "external_provider_unavailable", "message": "External recipe provider unavailable"},
        ) from exc
    finally:
        client.close()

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
                "nutritionPreview": _nutrition_preview(meal, db, fineli_client),
            }
            for meal in meals
        ]
    finally:
        fineli_client.close()
