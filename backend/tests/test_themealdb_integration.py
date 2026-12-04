import httpx

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.config import settings
from app.database import Base
from app.routers import external_recipes, meals
from app.integrations.themealdb.client import TheMealDbClient


def meal_payload() -> dict:
    return {
        "meals": [
            {
                "idMeal": "52771",
                "strMeal": "Spicy Arrabiata Penne",
                "strCategory": "Vegetarian",
                "strArea": "Italian",
                "strInstructions": "Cook the pasta.",
                "strMealThumb": "https://example.test/meal.jpg",
                "strYoutube": "https://youtube.com/watch?v=example",
                "strIngredient1": "Penne",
                "strMeasure1": "200g",
                "strIngredient2": "Tomato",
                "strMeasure2": "1 tin",
                "strIngredient3": "",
                "strMeasure3": "",
            }
        ]
    }


def test_themealdb_client_maps_meal_and_ingredients() -> None:
    client = TheMealDbClient(
        httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=meal_payload())
            )
        )
    )

    meals = client.search("Arrabiata")

    assert meals[0]["external_id"] == "52771"
    assert meals[0]["name"] == "Spicy Arrabiata Penne"
    assert meals[0]["ingredients"] == [
        {"name": "Penne", "amount": "200g"},
        {"name": "Tomato", "amount": "1 tin"},
    ]
    assert meals[0]["youtube_url"] == "https://youtube.com/watch?v=example"
    assert meals[0]["source"]["provider"] == "TheMealDB"


def test_meal_search_route_matches_frontend_contract(client, monkeypatch) -> None:
    from app.integrations.themealdb.client import TheMealDbClient

    def fake_search(self, query: str) -> list[dict]:
        assert query == "Arrabiata"
        return [
            {
                "external_id": "52771",
                "name": "Spicy Arrabiata Penne",
                "category": "Vegetarian",
                "area": "Italian",
                "instructions": "Cook the pasta.",
                "thumbnail_url": "https://example.test/meal.jpg",
                "tags": ["Pasta"],
                "youtube_url": "https://youtube.com/watch?v=example",
                "source_url": "https://example.test/recipe",
                "creative_commons_confirmed": None,
                "ingredients": [{"name": "Penne", "amount": "200g"}],
                "source": {},
            }
        ]

    monkeypatch.setattr(TheMealDbClient, "search", fake_search)

    response = client.get("/api/meals/search", params={"q": "Arrabiata"})

    assert response.status_code == 200
    assert response.json() == [
        {
            "id": "52771",
            "name": "Spicy Arrabiata Penne",
            "category": "Vegetarian",
            "area": "Italian",
            "instructions": "Cook the pasta.",
            "imageUrl": "https://example.test/meal.jpg",
            "tags": ["Pasta"],
            "youtubeUrl": "https://youtube.com/watch?v=example",
            "sourceUrl": "https://example.test/recipe",
            "creativeCommonsConfirmed": None,
            "ingredients": [{"name": "Penne", "measure": "200g"}],
            "nutritionPreview": {
                "energyKcal": None,
                "proteinG": None,
                "carbohydratesG": None,
                "fatG": None,
                "fiberG": None,
                "sugarsG": None,
                "saturatedFatG": None,
                "saltG": None,
                "completeFor": {
                    "energyKcal": False,
                    "proteinG": False,
                    "carbohydratesG": False,
                    "fatG": False,
                    "fiberG": False,
                    "sugarsG": False,
                    "saturatedFatG": False,
                    "saltG": False,
                },
                "coverage": {
                    "total_ingredients": 1,
                    "included_ingredients": 0,
                    "negligible_ingredients": 0,
                    "ratio": 0,
                },
                "status": "unavailable",
            },
        }
    ]


def test_meal_search_route_returns_complete_and_partial_fineli_estimates(
    client, monkeypatch
) -> None:
    class FakeFineliClient:
        def get_food(self, food_id: str) -> dict:
            foods = {
                "food-1": {
                    "id": "food-1",
                    "name": "Penne",
                    "units": [],
                    "nutrients_per_100g": {
                        "energy_kcal": 350,
                        "protein_g": 12,
                        "carbohydrates_g": 60,
                        "fat_g": 1.5,
                        "fiber_g": 3,
                        "sugars_g": 2,
                        "saturated_fat_g": 0.2,
                        "salt_g": 0.01,
                    },
                },
                "food-2": {
                    "id": "food-2",
                    "name": "Tomato",
                    "units": [],
                    "nutrients_per_100g": {
                        "energy_kcal": 18,
                        "protein_g": 0.9,
                        "carbohydrates_g": 3.9,
                        "fat_g": 0.2,
                        "sugars_g": 2.6,
                        "saturated_fat_g": 0.1,
                        "salt_g": 0.01,
                    },
                },
            }
            return foods[food_id]

        def close(self) -> None:
            pass

    def fake_search(self, query: str) -> list[dict]:
        common = {
            "category": "Pasta",
            "area": "Italian",
            "instructions": "Cook the penne.",
            "thumbnail_url": "https://example.test/penne.jpg",
            "tags": [],
            "youtube_url": None,
            "source_url": None,
            "creative_commons_confirmed": None,
        }
        return [
            {
                "external_id": "52771",
                "name": "Complete penne",
                **common,
                "ingredients": [
                    {"name": "Penne", "amount": "200g"},
                    {"name": "Tomato", "amount": "100g"},
                    {"name": "Salt", "amount": "to taste"},
                ],
            },
            {
                "external_id": "52772",
                "name": "Partially matched penne",
                **common,
                "ingredients": [
                    {"name": "Penne", "amount": "200g"},
                    {"name": "Unknown ingredient", "amount": "1 tin"},
                ],
            },
        ]

    def fake_mappings(db, ingredient_names) -> dict[str, dict]:
        food_ids = {"penne": "food-1", "tomato": "food-2"}
        return {
            key: {"fineli_id": food_ids[key], "confidence": "high"}
            for name in ingredient_names
            if (key := name.lower()) in food_ids
        }

    monkeypatch.setattr(TheMealDbClient, "search", fake_search)
    monkeypatch.setattr(meals, "get_fineli_client", lambda db: FakeFineliClient())
    monkeypatch.setattr(meals, "lookup_mappings", fake_mappings)

    response = client.get("/api/meals/search", params={"q": "Penne"})

    assert response.status_code == 200
    complete_preview, partial_preview = [
        meal["nutritionPreview"] for meal in response.json()
    ]
    assert complete_preview == {
        "energyKcal": 718,
        "proteinG": 24.9,
        "carbohydratesG": 123.9,
        "fatG": 3.2,
        "fiberG": 6,
        "sugarsG": 6.6,
        "saturatedFatG": 0.5,
        "saltG": 0.03,
        "completeFor": {
            "energyKcal": True,
            "proteinG": True,
            "carbohydratesG": True,
            "fatG": True,
            "fiberG": False,
            "sugarsG": True,
            "saturatedFatG": True,
            "saltG": True,
        },
        "coverage": {
            "total_ingredients": 3,
            "included_ingredients": 2,
            "negligible_ingredients": 1,
            "ratio": 1,
        },
        "status": "complete",
    }
    assert partial_preview == {
        "energyKcal": 700,
        "proteinG": 24,
        "carbohydratesG": 120,
        "fatG": 3,
        "fiberG": 6,
        "sugarsG": 4,
        "saturatedFatG": 0.4,
        "saltG": 0.02,
        "completeFor": {
            "energyKcal": False,
            "proteinG": False,
            "carbohydratesG": False,
            "fatG": False,
            "fiberG": False,
            "sugarsG": False,
            "saturatedFatG": False,
            "saltG": False,
        },
        "coverage": {
            "total_ingredients": 2,
            "included_ingredients": 1,
            "negligible_ingredients": 0,
            "ratio": 0.5,
        },
        "status": "partial",
    }


def test_themealdb_client_uses_configured_key_with_legacy_base_url(monkeypatch) -> None:
    requests = []
    client = TheMealDbClient(
        httpx.Client(
            transport=httpx.MockTransport(
                lambda request: (
                    requests.append(request)
                    or httpx.Response(200, json=meal_payload())
                )
            )
        )
    )
    monkeypatch.setattr(
        settings,
        "themealdb_api_base_url",
        "https://www.themealdb.com/api/json/v1/1",
    )
    monkeypatch.setattr(settings, "themealdb_api_key", "987")

    client.search("Arrabiata")

    assert str(requests[0].url) == (
        "https://www.themealdb.com/api/json/v1/987/search.php?s=Arrabiata"
    )


def test_themealdb_client_returns_none_for_missing_meal() -> None:
    client = TheMealDbClient(
        httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"meals": None})
            )
        )
    )

    assert client.get("99999") is None


def test_themealdb_client_raises_for_invalid_response() -> None:
    client = TheMealDbClient(
        httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json={"unexpected": []})
            )
        )
    )

    from app.integrations.fineli.client import ExternalProviderError

    try:
        client.search("anything")
    except ExternalProviderError:
        pass
    else:
        raise AssertionError("Expected ExternalProviderError")


def test_themealdb_search_cache_reuses_unexpired_response() -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)
    calls = 0

    def loader():
        nonlocal calls
        calls += 1
        return [{"external_id": "1", "source": {"retrieved_at": "now"}}]

    with session_factory() as db:
        first = external_recipes._cached_meals(db, "search", {"query": "pasta"}, loader)
        second = external_recipes._cached_meals(db, "search", {"query": "pasta"}, loader)

    assert first == second
    assert calls == 1


def test_themealdb_search_cache_enforces_max_size_and_handles_conflict(monkeypatch) -> None:
    from sqlalchemy import select
    from sqlalchemy.exc import IntegrityError

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, autoflush=False)
    monkeypatch.setattr(settings, "external_cache_max_size", 2)

    with session_factory() as db:
        for term in ("pasta", "soup", "curry"):
            external_recipes._cached_meals(
                db,
                "search",
                {"query": term},
                lambda t=term: [{"external_id": t, "source": {"retrieved_at": "now"}}],
            )
        rows = db.scalars(select(models.ExternalCacheEntry)).all()
        assert len(rows) == 2

        original_commit = db.commit

        def fail_commit():
            raise IntegrityError("INSERT", {}, Exception("duplicate key"))

        monkeypatch.setattr(db, "commit", fail_commit)
        result = external_recipes._cached_meals(
            db,
            "search",
            {"query": "salad"},
            lambda: [{"external_id": "salad", "source": {"retrieved_at": "now"}}],
        )
        monkeypatch.setattr(db, "commit", original_commit)
        assert result[0]["external_id"] == "salad"


def test_meals_search_route_uses_cache_across_requests(client, monkeypatch) -> None:
    calls = 0

    def fake_search(self, query: str) -> list[dict]:
        nonlocal calls
        calls += 1
        return [
            {
                "external_id": "52771",
                "name": "Spicy Arrabiata Penne",
                "category": "Vegetarian",
                "area": "Italian",
                "instructions": "Cook the pasta.",
                "thumbnail_url": "https://example.test/meal.jpg",
                "tags": ["Pasta"],
                "youtube_url": None,
                "source_url": None,
                "creative_commons_confirmed": None,
                "ingredients": [{"name": "Penne", "amount": "200g"}],
                "source": {"retrieved_at": "2026-01-01T00:00:00+00:00"},
            }
        ]

    monkeypatch.setattr(TheMealDbClient, "search", fake_search)

    first = client.get("/api/meals/search", params={"q": "Arrabiata"})
    second = client.get("/api/meals/search", params={"q": "arrabiata"})

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()
    assert calls == 1
