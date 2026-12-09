from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware

from app import models  # noqa: F401  (registers tables on Base.metadata)
from app.config import settings
from app.database import (
    Base,
    engine,
    ensure_account_columns,
    ensure_fineli_classification_columns,
    ensure_fineli_search_indexes,
    ensure_recipe_ownership_ready,
    ensure_recipe_source_columns,
)
from app.routers import recipes
from app.routers import auth, external_recipes, ingredients, meals, nutrition


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Create missing tables automatically for local development.
    Base.metadata.create_all(bind=engine)
    ensure_fineli_classification_columns(engine)
    ensure_recipe_source_columns(engine)
    ensure_account_columns(engine)
    ensure_fineli_search_indexes(engine)
    ensure_recipe_ownership_ready(engine)
    yield


app = FastAPI(title="Recipe API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

if settings.oauth_state_secret:
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.oauth_state_secret,
        same_site="lax",
        https_only=settings.session_cookie_secure,
    )

app.include_router(auth.router, prefix="/api")
app.include_router(recipes.router, prefix="/api")
app.include_router(meals.router, prefix="/api")
app.include_router(ingredients.router, prefix="/api")
app.include_router(nutrition.router, prefix="/api")
app.include_router(external_recipes.router, prefix="/api")


@app.get("/api/health")
def health():
    return {"status": "ok"}
