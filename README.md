# Recipe App

School project: a recipe search, management, and nutrition estimation web application powered by TheMealDB and Fineli.

| Layer    | Tech                                  |
| -------- | ------------------------------------- |
| Frontend | TypeScript, React, Vite               |
| Backend  | Python, FastAPI, SQLAlchemy           |
| Database | PostgreSQL (via Docker for local dev) |

## Features

- **External recipe search & import (TheMealDB)**: Search meals on the homepage (`/`, `/meals/search`), view recipe details with images and source attribution, and import them into your local recipe library (`POST /api/external-recipes/id/{external_id}/import`, deduplicated by provider ID). Fineli provides whole-recipe estimates for calories, protein, carbohydrates, fat, fiber, sugars, saturated fat, and salt, with nutrient-specific coverage-aware filters. Additional browse/filter/lookup routes live under `/api/external-recipes/...`.
- **Anonymous accounts and login**: Browse publicly without signing up; guest recipes are private to the browser session. Register or log in with email/password or Google, and guest recipes transfer to the account. Registered recipes are private to their owner.
- **Custom recipes & ingredient editing**: Create your own recipes (`/new`) with optional Fineli food matching, browse your saved recipes (`/my-recipes`), edit saved ingredient quantities and units (`PUT /api/recipes/{id}/ingredients` via **Edit ingredients**), and delete recipes.
- **Fineli ingredient matching (auto & manual)**: Automatically match imported or unmapped ingredients (`POST /api/recipes/{id}/ingredients/auto-match`) using curated TheMealDB-to-Fineli mappings (`ingredient_mappings`) and exact basic-food lookups, or manually search and confirm candidates per ingredient (`/api/ingredients/suggestions`, `/api/ingredients/search`, `PUT /api/recipes/{id}/ingredients/{ingredient_id}/nutrition-source`).
- **Unit & measure conversions**: Parse recipe amounts (metric `g`/`kg`/`ml`/`l`, fractions, negligible phrases like `"to taste"`, and Fineli household units from `fineli_food_units`) into grams with explicit `conversion_status` tracking (`exact`, `estimated`, `negligible`, `unknown`, `unmatched`).
- **Nutrition calculation**: Calculate and store recipe nutrition snapshots (`POST /api/recipes/{id}/nutrition/recalculate`, `GET /api/recipes/{id}/nutrition`), including normalized core macros, per-serving values, detailed Fineli micronutrients, ingredient coverage, and per-ingredient inclusion/skip reasons.

## Project structure

```
recipe-app/
├── docker-compose.yml               # PostgreSQL for local development
├── README.md
├── API_USAGE.md                     # TheMealDB & Fineli integration guidelines
├── FINELI_DATA_GUIDE.md             # Fineli Rel20 dataset, importer & nutrition notes
├── TESTING.md                       # Automated test coverage & validation guide
├── backend/
│   ├── requirements.txt
│   ├── requirements-dev.txt         # pytest and test dependencies
│   ├── .env.example                 # copy to .env
│   ├── data/
│   │   └── fineli/                  # gitignored Fineli CSVs staged by download_fineli
│   ├── tests/                       # pytest suite (isolated in-memory SQLite)
│   └── app/
│       ├── main.py                  # FastAPI app, CORS, router registration, startup checks
│       ├── config.py                # settings from environment / .env
│       ├── database.py              # engine, session, get_db, additive schema/index helpers
│       ├── models.py                # SQLAlchemy tables (User/session, Recipe, Ingredient,
│       │                            #   RecipeSource, Nutrition*, Fineli*, and mappings)
│       ├── schemas.py               # Pydantic request/response models
│       ├── data/                    # curated Fineli aliases & TheMealDB-to-Fineli mappings
│       ├── integrations/
│       │   ├── fineli/              # Fineli local/HTTP clients, factory, matching, measure conversion
│       │   └── themealdb/           # TheMealDB API client
│       ├── routers/
│       │   ├── auth.py              # anonymous sessions, email/password and Google login
│       │   ├── recipes.py           # /api/recipes CRUD, ingredient editing & matching
│       │   ├── external_recipes.py  # /api/external-recipes browse, lookup & import
│       │   ├── meals.py             # /api/meals/search endpoint
│       │   ├── ingredients.py       # /api/ingredients Fineli search & suggestions
│       │   └── nutrition.py         # /api/recipes/{id}/nutrition calculation & retrieval
│       └── scripts/
│           ├── bootstrap_legacy_owner.py # assign pre-account recipes to designated owner
│           ├── download_fineli.py   # stages Fineli CSVs from the Rel20 ZIP
│           ├── import_fineli.py     # imports Fineli foods, components, nutrients & units
│           ├── import_mappings.py   # imports curated TheMealDB-to-Fineli mappings
│           ├── generate_ingredient_mappings.py
│           ├── migrate_db.py        # standalone additive schema migration script
│           └── progress.py
└── frontend/
    ├── package.json
    ├── vite.config.ts               # dev proxy: /api -> localhost:8000
    └── src/
        ├── main.tsx
        ├── App.tsx                  # header + routes
        ├── api.ts                   # all backend calls live here
        ├── types.ts                 # TS types mirroring backend schemas
        ├── index.css
        ├── vite-env.d.ts
        ├── components/              # HeaderSearch, Logo
        ├── pages/                   # MealSearchPage, RecipeListPage, RecipeDetailPage,
        │                            #   RecipeFormPage (+ page tests)
        ├── styles/                  # RecipeDetailPage.css, RecipeFormPage.css
        └── test/                    # Vitest setup
```

## Requirements

- [Node.js](https://nodejs.org/) 20+
- [Python](https://www.python.org/) 3.11+
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (for the database)
  - No Docker? Install PostgreSQL locally, create a database `recipes` with user/password
    `recipes`, or change `DATABASE_URL` in `backend/.env`.

## Running it (3 terminals in VS Code)

### 1. Database

From the repository root, start the database:

```powershell
docker compose up -d db
```

### 2. Backend

Open a terminal in the repository root, then run each command below in order. Keep
using this same terminal for the backend.

```powershell
Set-Location backend
```

Create the virtual environment once:

```powershell
python -m venv .venv
```

Activate it whenever you open a new backend terminal:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install the backend dependencies:

```powershell
python -m pip install -r requirements.txt
```

Create `backend/.env` once. If it already exists, do not overwrite it; make sure its
`DATABASE_URL` is `postgresql+psycopg://recipes:recipes@127.0.0.1:5433/recipes`.

```powershell
Copy-Item .env.example .env
```

Start the backend and leave this terminal open:

```powershell
python -m uvicorn app.main:app --reload
```

Wait for `Application startup complete`. The API health check is
http://localhost:8000/api/health, and interactive API docs are at
http://localhost:8000/docs. Missing tables, additive columns, and PostgreSQL search
indexes are created automatically on startup. For a fresh database, set up Google OAuth
only if you want Google sign-in:

1. Create a Google OAuth client and add this authorized redirect URI:
   `http://localhost:8000/api/auth/google/callback`
2. Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `OAUTH_STATE_SECRET` in
   `backend/.env`. Generate the state secret with:

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

Never commit `backend/.env` or its secrets. Email/password sign-in works without Google
credentials.

For production, set `SESSION_COOKIE_SECURE=true` so browsers send the session cookie
only over HTTPS. Keep `OAUTH_STATE_SECRET` private and use the exact public callback
URL configured for the Google OAuth client.

To update an existing database schema manually without starting the API server, run
from `backend/`:

```powershell
python -m app.scripts.migrate_db
```

If the backend reports that recipe ownership migration is incomplete, first update the
database schema:

```powershell
python -m app.scripts.migrate_db
```

**Recommended: preserve the recipes.** Set `LEGACY_OWNER_EMAIL` in `backend/.env`, then
provision that owner and assign the existing recipes:

```powershell
python -m app.scripts.bootstrap_legacy_owner
```

The command prompts for the owner's password if the account does not already have one.

If the unowned recipes are confirmed disposable, you can instead permanently delete them
and their associated sources, ingredients, and nutrition-calculation data:

```powershell
python -m app.scripts.delete_legacy_recipes
```

Review the deletion summary and type `DELETE` to confirm. Back up the database first.
For non-interactive use, pass `--yes` only after reviewing the summary. The script deletes
only recipes whose `owner_id` is null; unowned source records attached to other recipes
are left untouched and reported. The application refuses to start while unowned recipes
or source records remain. Ownership schema changes for existing databases currently
support PostgreSQL; do not run them against an old SQLite database.

To check the API from another PowerShell terminal:

```powershell
Invoke-RestMethod http://localhost:8000/api/health
```

To stop the backend, press `Ctrl+C` in its terminal. To leave the virtual environment
after stopping the backend, run:

```powershell
deactivate
```

If PowerShell blocks virtual-environment activation, skip activation and run the
backend tools through the environment's Python instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

On macOS/Linux, run the following commands from the repository root, in order:

```bash
cd backend
```

```bash
python3 -m venv .venv
```

```bash
source .venv/bin/activate
```

```bash
python -m pip install -r requirements.txt
```

```bash
cp .env.example .env
```

```bash
python -m uvicorn app.main:app --reload
```

To leave the virtual environment on macOS/Linux, run `deactivate` after stopping
the backend with `Ctrl+C`.

### Fineli nutrition data (one-time setup)

Fineli's API blocks our backend (Cloudflare), so nutrition data is imported from the open
data package instead. The data is not stored in git.
The staging and import commands display progress while processing the data.

1. Download the Fineli Rel20 nutrient-data ZIP in your browser and move it to the
   repository root. Keep the filename `Fineli_Rel20__74_ravintotekij__.zip`.
2. From `backend/`, stage the required CSV files into `backend/data/fineli/`:

   ```powershell
   python -m app.scripts.download_fineli
   ```

   Use `--output-dir` to change the staging directory.
3. With the database running, import the data from `backend/`:

   ```powershell
   python -m app.scripts.import_fineli
   ```

4. Optionally (recommended), import the curated TheMealDB-to-Fineli ingredient mappings into
   the `ingredient_mappings` table from `backend/`:

   ```powershell
   python -m app.scripts.import_mappings
   ```

The backend uses the imported local dataset for Fineli lookups and does not rely on
Fineli's online API. Re-running the import safely replaces the previous Fineli dataset.
Data: Fineli, Finnish Institute for Health and Welfare (THL), CC BY 4.0.

### Backend API tests

The backend tests use an isolated in-memory SQLite database and do not require
Docker or modify the local PostgreSQL database.

From the repository root, switch to `backend/`:

```powershell
Set-Location backend
```

Activate the virtual environment:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install the test dependencies:

```powershell
python -m pip install -r requirements-dev.txt
```

Run the tests:

```powershell
python -m pytest -q
```

To include a backend coverage report:

```powershell
python -m pip install pytest-cov
python -m pytest --cov=app --cov-report=term-missing -q
```

### 3. Frontend

Open another terminal in the repository root and switch to `frontend/`:

```powershell
Set-Location frontend
```

Install the frontend dependencies:

```powershell
npm install
```

Start the frontend:

```powershell
npm run dev
```

Open http://localhost:5173. Leave this terminal open while using the app. Stop the
frontend with `Ctrl+C`.

The homepage searches TheMealDB via `/api/meals/search?q=...` and lets you inspect
and import meals into your local library. Saved recipes are available at
http://localhost:5173/my-recipes, where each recipe detail page supports Fineli
ingredient matching (auto-match and manual search), editing ingredient quantities/units,
and calculating nutrition estimates.

### Frontend tests

Open another terminal in the repository root and switch to `frontend/`:

```powershell
Set-Location frontend
```

Run the frontend tests:

```powershell
npm test
```

## VS Code

Open the `recipe-app` folder (not a subfolder). VS Code will suggest the recommended
extensions. Select the Python interpreter at `backend/.venv`. There is also a
"Backend: FastAPI (debug)" launch config under Run and Debug (F5).

## Working together

- Make a Git repo and push it to GitHub; each person works on their own branch and opens
  pull requests into `main`.
- `.env` files are git-ignored. Never commit passwords; share changes to settings by
  updating `.env.example`.
- When you change a backend schema in `backend/app/schemas.py`, update
  `frontend/src/types.ts` to match.

## Documentation

- [FINELI_DATA_GUIDE.md](FINELI_DATA_GUIDE.md) — Fineli Rel20 dataset structure, staging/importing, unit conversions, and nutrition caveats.
- [API_USAGE.md](API_USAGE.md) — Reference guide and integration rules for TheMealDB and Fineli.
- [TESTING.md](TESTING.md) — Current automated test status and instructions for backend and frontend suites.

## Ideas for next steps

- Edit recipe metadata and ingredient list (title, description, instructions, servings, and adding/removing ingredients; editing existing ingredient quantities/units is already supported via `PUT /api/recipes/{id}/ingredients` and the **Edit ingredients** view)
- Categories / tags (many-to-many table)
- Custom recipe images (upload or URL for user-created and saved recipes; external TheMealDB search cards already show images and imports store `image_url`)
- Password reset and email verification
- Adopt Alembic for future schema changes; back up existing PostgreSQL databases before running ownership migrations
