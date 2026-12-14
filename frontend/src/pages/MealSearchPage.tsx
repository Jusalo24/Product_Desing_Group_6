import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import type {
  MealNutrientKey,
  MealNutritionPreview,
  MealSearchResult as Meal,
} from "../types";

type AdvancedNutrientKey = Exclude<MealNutrientKey, "energyKcal" | "proteinG">;

type AdvancedNutrientFilter = {
  key: AdvancedNutrientKey;
  label: string;
  nutrientLabel: string;
  direction: "maximum" | "minimum";
  upperBound: number;
  step: number;
};

const MEAL_NUTRIENT_KEYS: MealNutrientKey[] = [
  "energyKcal",
  "proteinG",
  "carbohydratesG",
  "fatG",
  "fiberG",
  "sugarsG",
  "saturatedFatG",
  "saltG",
];

const ADVANCED_NUTRIENT_FILTERS: AdvancedNutrientFilter[] = [
  {
    key: "carbohydratesG",
    label: "Maximum carbohydrates per recipe",
    nutrientLabel: "Carbohydrates",
    direction: "maximum",
    upperBound: 600,
    step: 10,
  },
  {
    key: "fatG",
    label: "Maximum total fat per recipe",
    nutrientLabel: "Total fat",
    direction: "maximum",
    upperBound: 300,
    step: 5,
  },
  {
    key: "fiberG",
    label: "Minimum fiber per recipe",
    nutrientLabel: "Fiber",
    direction: "minimum",
    upperBound: 100,
    step: 5,
  },
  {
    key: "sugarsG",
    label: "Maximum sugars per recipe",
    nutrientLabel: "Sugars",
    direction: "maximum",
    upperBound: 300,
    step: 10,
  },
  {
    key: "saturatedFatG",
    label: "Maximum saturated fat per recipe",
    nutrientLabel: "Saturated fat",
    direction: "maximum",
    upperBound: 100,
    step: 5,
  },
  {
    key: "saltG",
    label: "Maximum salt per recipe",
    nutrientLabel: "Salt",
    direction: "maximum",
    upperBound: 50,
    step: 1,
  },
];

const INITIAL_ADVANCED_NUTRIENT_FILTERS: Record<AdvancedNutrientKey, number> = {
  carbohydratesG: 600,
  fatG: 300,
  fiberG: 0,
  sugarsG: 300,
  saturatedFatG: 100,
  saltG: 50,
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isOptionalText(value: unknown): value is string | null {
  return value === null || typeof value === "string";
}

function isNutritionPreview(value: unknown): value is MealNutritionPreview {
  if (
    !isRecord(value) ||
    !isRecord(value.coverage) ||
    !isRecord(value.completeFor)
  ) {
    return false;
  }
  const { coverage, completeFor } = value;
  return (
    MEAL_NUTRIENT_KEYS.every((key) => {
      const nutrient = value[key];
      return (
        (nutrient === null ||
          (typeof nutrient === "number" && Number.isFinite(nutrient))) &&
        typeof completeFor[key] === "boolean"
      );
    }) &&
    (value.totalGrams === undefined ||
      value.totalGrams === null ||
      (typeof value.totalGrams === "number" &&
        Number.isFinite(value.totalGrams) &&
        value.totalGrams >= 0)) &&
    typeof coverage.total_ingredients === "number" &&
    Number.isInteger(coverage.total_ingredients) &&
    coverage.total_ingredients >= 0 &&
    typeof coverage.included_ingredients === "number" &&
    Number.isInteger(coverage.included_ingredients) &&
    coverage.included_ingredients >= 0 &&
    typeof coverage.negligible_ingredients === "number" &&
    Number.isInteger(coverage.negligible_ingredients) &&
    typeof coverage.ratio === "number" &&
    Number.isFinite(coverage.ratio) &&
    coverage.ratio >= 0 &&
    coverage.ratio <= 1 &&
    (value.status === "complete" ||
      value.status === "partial" ||
      value.status === "unavailable")
  );
}

function isMeal(value: unknown): value is Meal {
  if (!isRecord(value)) return false;

  return (
    typeof value.id === "string" &&
    typeof value.name === "string" &&
    isOptionalText(value.category) &&
    isOptionalText(value.area) &&
    isOptionalText(value.instructions) &&
    isOptionalText(value.imageUrl) &&
    isOptionalText(value.sourceUrl) &&
    isOptionalText(value.youtubeUrl) &&
    isOptionalText(value.creativeCommonsConfirmed) &&
    Array.isArray(value.tags) &&
    value.tags.every((tag) => typeof tag === "string") &&
    Array.isArray(value.ingredients) &&
    value.ingredients.every(
      (ingredient) =>
        isRecord(ingredient) &&
        typeof ingredient.name === "string" &&
        isOptionalText(ingredient.measure),
    ) &&
    isNutritionPreview(value.nutritionPreview)
  );
}

function scalePreviewNutrient(
  value: number | null,
  totalGrams: number | null | undefined,
  per100g: boolean,
): number | null {
  if (value === null) return null;
  if (!per100g) return value;
  if (totalGrams == null || totalGrams <= 0) return null;
  return (value * 100) / totalGrams;
}

function getNutritionLabel(
  preview: MealNutritionPreview,
  showPer100g = false,
): string {
  if (preview.status === "unavailable") {
    return "Fineli nutrition estimate unavailable";
  }
  if (showPer100g && (preview.totalGrams == null || preview.totalGrams <= 0)) {
    return "Fineli per 100 g estimate unavailable";
  }
  const scaledEnergy = scalePreviewNutrient(
    preview.energyKcal,
    preview.totalGrams,
    showPer100g,
  );
  const scaledProtein = scalePreviewNutrient(
    preview.proteinG,
    preview.totalGrams,
    showPer100g,
  );
  const energy =
    scaledEnergy === null
      ? "calories unavailable"
      : `${Math.round(scaledEnergy)} kcal`;
  const protein =
    scaledProtein === null
      ? "protein unavailable"
      : `${scaledProtein.toFixed(1)} g protein`;
  const scope = showPer100g ? "per 100 g" : "for whole recipe";
  return `${preview.status === "partial" ? "Partial estimate" : "Estimate"} ${scope}: ${energy} · ${protein}`;
}

function getCoverageLabel(preview: MealNutritionPreview): string {
  const measurableIngredients =
    preview.coverage.total_ingredients -
    preview.coverage.negligible_ingredients;
  if (measurableIngredients === 0) return "No measurable ingredients listed";
  return `${preview.coverage.included_ingredients}/${measurableIngredients} measurable ingredients covered · ${Math.round(preview.coverage.ratio * 100)}%`;
}

function matchesNutrientFilter(
  preview: MealNutritionPreview,
  key: MealNutrientKey,
  bound: number,
  direction: "maximum" | "minimum",
): boolean {
  const value = preview[key];
  if (!preview.completeFor[key] || value === null) return false;
  return direction === "maximum" ? value <= bound : value >= bound;
}

function formatNutrientValue(value: number): string {
  return Number(value.toFixed(2)).toString();
}

function AdvancedNutritionDetails({
  preview,
  showPer100g = false,
}: {
  preview: MealNutritionPreview;
  showPer100g?: boolean;
}) {
  return (
    <details className="advanced-nutrition-details">
      <summary>
        {showPer100g
          ? "Advanced nutrition details (per 100 g)"
          : "Advanced nutrition details"}
      </summary>
      <ul>
        {ADVANCED_NUTRIENT_FILTERS.map((filter) => {
          const value = scalePreviewNutrient(
            preview[filter.key],
            preview.totalGrams,
            showPer100g,
          );
          return (
            <li key={filter.key}>
              {filter.nutrientLabel}:{" "}
              {value === null
                ? "Unavailable"
                : `${formatNutrientValue(value)} g${
                    showPer100g ? " / 100 g" : ""
                  }${
                    preview.completeFor[filter.key]
                      ? ""
                      : " (partial; not filterable)"
                  }`}
            </li>
          );
        })}
      </ul>
    </details>
  );
}

// Example recipes shown on the homepage before the user searches.
// Clicking one runs a TheMealDB search for `query`.
const FEATURED_RECIPES = [
  {
    title: "Spicy Arrabiata Penne",
    query: "Arrabiata",
    emoji: "🍝",
    background: "linear-gradient(135deg, #f6d5c3, #e8a07c)",
  },
  {
    title: "Teriyaki Chicken",
    query: "Teriyaki",
    emoji: "🍗",
    background: "linear-gradient(135deg, #f3e3b5, #d9b25f)",
  },
  {
    title: "Hearty Homemade Soup",
    query: "soup",
    emoji: "🍲",
    background: "linear-gradient(135deg, #d8e8c8, #9cbf7d)",
  },
];

const MAX_RECIPE_CALORIES = 3000;
const MAX_RECIPE_PROTEIN_G = 200;
const BROWSE_LETTERS = "abcdefghijklmnopqrstuvwxyz".split("");

export default function MealSearchPage({
  browseMode = false,
}: {
  browseMode?: boolean;
}) {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const query = (params.get("q") ?? "").trim();
  const rawLetter = (params.get("letter") ?? "a").trim().toLowerCase();
  const browseLetter = /^[a-z]$/.test(rawLetter) ? rawLetter : "a";
  const isBrowsing = browseMode && !query;
  const [meals, setMeals] = useState<Meal[]>([]);
  const [selectedMeal, setSelectedMeal] = useState<Meal | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [savingMealId, setSavingMealId] = useState<string | null>(null);
  const [saveError, setSaveError] = useState("");
  const [maxCalories, setMaxCalories] = useState(MAX_RECIPE_CALORIES);
  const [minProtein, setMinProtein] = useState(0);
  const [advancedNutrientFilters, setAdvancedNutrientFilters] = useState(
    INITIAL_ADVANCED_NUTRIENT_FILTERS,
  );
  const [showPer100g, setShowPer100g] = useState(false);
  const selectedMealRef = useRef<HTMLElement>(null);
  const selectedMealHeadingRef = useRef<HTMLHeadingElement>(null);

  function resetNutritionFilters() {
    setMaxCalories(MAX_RECIPE_CALORIES);
    setMinProtein(0);
    setAdvancedNutrientFilters({ ...INITIAL_ADVANCED_NUTRIENT_FILTERS });
  }

  function openMeal(meal: Meal) {
    setSaveError("");
    setSelectedMeal(meal);
  }

  function closeSelectedMeal() {
    setSelectedMeal(null);
    setSaveError("");
  }

  const activeAdvancedFilterCount = ADVANCED_NUTRIENT_FILTERS.filter(
    (filter) => {
      const value = advancedNutrientFilters[filter.key];
      return filter.direction === "maximum"
        ? value < filter.upperBound
        : value > 0;
    },
  ).length;
  const activeNutritionFilterCount =
    Number(maxCalories < MAX_RECIPE_CALORIES) +
    Number(minProtein > 0) +
    activeAdvancedFilterCount;
  const hasNutritionFilters = activeNutritionFilterCount > 0;
  const visibleMeals = meals.filter((meal) => {
    const preview = meal.nutritionPreview;
    if (
      maxCalories < MAX_RECIPE_CALORIES &&
      !matchesNutrientFilter(preview, "energyKcal", maxCalories, "maximum")
    ) {
      return false;
    }
    if (
      minProtein > 0 &&
      !matchesNutrientFilter(preview, "proteinG", minProtein, "minimum")
    ) {
      return false;
    }
    return ADVANCED_NUTRIENT_FILTERS.every((filter) => {
      const bound = advancedNutrientFilters[filter.key];
      const isActive =
        filter.direction === "maximum"
          ? bound < filter.upperBound
          : bound > 0;
      return (
        !isActive ||
        matchesNutrientFilter(
          preview,
          filter.key,
          bound,
          filter.direction,
        )
      );
    });
  });

  async function saveSelectedMeal() {
    if (!selectedMeal) return;
    setSavingMealId(selectedMeal.id);
    setSaveError("");
    try {
      const recipe = await api.importExternalRecipe(selectedMeal.id);
      navigate(`/recipes/${recipe.id}`);
    } catch (err) {
      setSaveError(
        err instanceof Error
          ? `Could not save recipe: ${err.message}`
          : "Could not save recipe.",
      );
    } finally {
      setSavingMealId(null);
    }
  }

  useEffect(() => {
    if (!selectedMeal) return;
    selectedMealRef.current?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    selectedMealHeadingRef.current?.focus({ preventScroll: true });
  }, [selectedMeal?.id]);

  useEffect(() => {
    resetNutritionFilters();
    setSaveError("");
    if (!query && !isBrowsing) {
      setMeals([]);
      setSelectedMeal(null);
      setError("");
      setLoading(false);
      return;
    }

    let cancelled = false;

    async function loadMeals() {
      setLoading(true);
      setError("");
      setMeals([]);
      setSelectedMeal(null);

      try {
        const body = isBrowsing
          ? await api.browseMeals(browseLetter)
          : await api.searchMeals(query);
        if (!Array.isArray(body) || !body.every(isMeal)) {
          throw new Error("TheMealDB returned an unexpected response.");
        }
        if (cancelled) return;

        setMeals(body);
        if (body.length === 0) {
          setError(
            isBrowsing
              ? `No recipes found starting with “${browseLetter.toUpperCase()}”. Try another letter.`
              : "No recipes found. Try another search term.",
          );
        }
      } catch (err) {
        if (cancelled) return;
        console.error("TheMealDB search failed:", err);
        setError(
          err instanceof Error
            ? `Recipe search failed: ${err.message}`
            : "Recipe search failed for an unknown reason.",
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    void loadMeals();
    return () => {
      cancelled = true;
    };
  }, [query, isBrowsing, browseLetter]);

  if (!query && !isBrowsing) {
    return (
      <section>
        <h1 className="section-title">
          <span>Dinner tonight</span>
        </h1>
        <div className="feature-grid">
          {FEATURED_RECIPES.map((recipe) => (
            <Link
              key={recipe.query}
              to={`/?q=${encodeURIComponent(recipe.query)}`}
              className="feature-card"
            >
              <div
                className="feature-card__image"
                style={{ background: recipe.background }}
              >
                <span aria-hidden="true">{recipe.emoji}</span>
              </div>
              <h2 className="feature-card__title">{recipe.title}</h2>
            </Link>
          ))}
        </div>
      </section>
    );
  }

  return (
    <section>
      <h1 className="section-title">
        <span>{isBrowsing ? "Browse recipes" : `Results for “${query}”`}</span>
      </h1>

      {isBrowsing && (
        <nav className="browse-letters" aria-label="Browse by letter">
          {BROWSE_LETTERS.map((letter) => (
            <button
              key={letter}
              type="button"
              className={`button secondary browse-letter-button${letter === browseLetter ? " nutrition-mode-button--active" : ""}`}
              aria-pressed={letter === browseLetter}
              onClick={() => setParams({ letter })}
            >
              {letter.toUpperCase()}
            </button>
          ))}
        </nav>
      )}

      <details
        className="nutrition-filters panel"
        aria-label="Fineli nutrition filters"
      >
        <summary>
          Filter by nutrition
          {hasNutritionFilters ? ` (${activeNutritionFilterCount} active)` : ""}
        </summary>
        <p className="muted-copy">
          Filters use estimated totals for the whole recipe. Each active filter
          requires complete Fineli coverage for that nutrient. Ingredient
          amounts may be estimated from TheMealDB measures.
        </p>
        <div className="nutrition-filters__fields">
          <label>
            Maximum calories per recipe
            <input
              type="range"
              min="0"
              max={MAX_RECIPE_CALORIES}
              step="50"
              aria-label="Maximum calories per recipe"
              aria-valuetext={
                maxCalories === MAX_RECIPE_CALORIES
                  ? "No limit"
                  : `Maximum ${maxCalories} kilocalories`
              }
              value={maxCalories}
              onChange={(event) => setMaxCalories(Number(event.target.value))}
            />
            <span className="nutrition-filters__value" aria-live="polite">
              {maxCalories === MAX_RECIPE_CALORIES
                ? "No limit"
                : `≤ ${maxCalories} kcal`}
            </span>
          </label>
          <label>
            Minimum protein per recipe (g)
            <input
              type="range"
              min="0"
              max={MAX_RECIPE_PROTEIN_G}
              step="5"
              aria-label="Minimum protein per recipe (g)"
              aria-valuetext={
                minProtein === 0
                  ? "No minimum"
                  : `Minimum ${minProtein} grams of protein`
              }
              value={minProtein}
              onChange={(event) => setMinProtein(Number(event.target.value))}
            />
            <span className="nutrition-filters__value" aria-live="polite">
              {minProtein === 0 ? "No minimum" : `≥ ${minProtein} g`}
            </span>
          </label>
          {ADVANCED_NUTRIENT_FILTERS.map((filter) => {
            const value = advancedNutrientFilters[filter.key];
            const inactive =
              filter.direction === "maximum"
                ? value === filter.upperBound
                : value === 0;
            const directionLabel =
              filter.direction === "maximum" ? "Maximum" : "Minimum";
            return (
              <label key={filter.key}>
                {filter.label}
                <input
                  type="range"
                  min="0"
                  max={filter.upperBound}
                  step={filter.step}
                  aria-label={filter.label}
                  aria-valuetext={
                    inactive
                      ? filter.direction === "maximum"
                        ? "No maximum"
                        : "No minimum"
                      : `${directionLabel} ${value} grams`
                  }
                  value={value}
                  onChange={(event) =>
                    setAdvancedNutrientFilters((current) => ({
                      ...current,
                      [filter.key]: Number(event.target.value),
                    }))
                  }
                />
                <span className="nutrition-filters__value" aria-live="polite">
                  {inactive
                    ? filter.direction === "maximum"
                      ? "No maximum"
                      : "No minimum"
                    : `${filter.direction === "maximum" ? "≤" : "≥"} ${value} g`}
                </span>
              </label>
            );
          })}
        </div>
        {hasNutritionFilters && (
          <div className="nutrition-filters__actions">
            <button
              type="button"
              className="button secondary"
              onClick={resetNutritionFilters}
            >
              Reset filters
            </button>
          </div>
        )}
      </details>

      <div className="nutrition-display-toggle">
        <button
          type="button"
          className={`button secondary nutrition-mode-button${showPer100g ? " nutrition-mode-button--active" : ""}`}
          aria-pressed={showPer100g}
          onClick={() => setShowPer100g((current) => !current)}
        >
          Show nutrition per 100 g
        </button>
      </div>

      {loading && <p role="status">Loading...</p>}
      {error && <p role="alert">{error}</p>}

      {selectedMeal && (
        <section
          ref={selectedMealRef}
          aria-labelledby="selected-meal-title"
          className="panel selected-meal"
        >
          <div className="selected-meal__header">
            <div>
              <p className="eyebrow">Selected recipe</p>
              <h2 id="selected-meal-title" ref={selectedMealHeadingRef} tabIndex={-1}>
                {selectedMeal.name}
              </h2>
            </div>
            <button
              type="button"
              className="button secondary"
              onClick={closeSelectedMeal}
            >
              Close
            </button>
          </div>
          <p className="muted-copy">
            {[selectedMeal.category, selectedMeal.area]
              .filter(Boolean)
              .join(" · ")}
          </p>
          <p className="nutrition-preview">
            {getNutritionLabel(selectedMeal.nutritionPreview, showPer100g)}
            <br />
            {getCoverageLabel(selectedMeal.nutritionPreview)}
          </p>
          <AdvancedNutritionDetails
            preview={selectedMeal.nutritionPreview}
            showPer100g={showPer100g}
          />
          <p>
            <a
              href={`https://www.themealdb.com/meal/${encodeURIComponent(selectedMeal.id)}`}
              target="_blank"
              rel="noreferrer"
            >
              Open recipe on TheMealDB
            </a>
          </p>

          <h3>Ingredients</h3>
          {selectedMeal.ingredients.length > 0 ? (
            <ul>
              {selectedMeal.ingredients.map((ingredient, index) => (
                <li key={`${ingredient.name}-${index}`}>
                  {ingredient.measure ? `${ingredient.measure} ` : ""}
                  {ingredient.name}
                </li>
              ))}
            </ul>
          ) : (
            <p>No ingredients listed.</p>
          )}

          <h3>Instructions</h3>
          {selectedMeal.instructions ? (
            <p className="instructions">
              {selectedMeal.instructions}
            </p>
          ) : (
            <p>No instructions provided.</p>
          )}

          {selectedMeal.sourceUrl && (
            <p>
              <a href={selectedMeal.sourceUrl} target="_blank" rel="noreferrer">
                Original source
              </a>
            </p>
          )}
          {selectedMeal.youtubeUrl && (
            <p>
              <a href={selectedMeal.youtubeUrl} target="_blank" rel="noreferrer">
                Watch video tutorial
              </a>
            </p>
          )}

          <button
            type="button"
            className="button"
            onClick={saveSelectedMeal}
            disabled={savingMealId === selectedMeal.id}
          >
            {savingMealId === selectedMeal.id
              ? "Saving recipe…"
              : "Save recipe for nutrition"}
          </button>
          {saveError && <p role="alert">{saveError}</p>}
        </section>
      )}

      <section aria-label="Search results" className="feature-grid">
        {visibleMeals.map((meal) => (
          <article key={meal.id} className="feature-card">
            {meal.imageUrl ? (
              <img
                src={meal.imageUrl}
                alt=""
                loading="lazy"
                className="feature-card__image"
              />
            ) : (
              <div className="feature-card__image feature-card__image--empty">
                <span aria-hidden="true">🍽️</span>
              </div>
            )}
            <h2 className="feature-card__title">{meal.name}</h2>
            <p className="feature-card__meta">
              {[meal.category, meal.area].filter(Boolean).join(" · ")}
            </p>
            <p className="feature-card__meta nutrition-preview">
              {getNutritionLabel(meal.nutritionPreview, showPer100g)}
              <br />
              {getCoverageLabel(meal.nutritionPreview)}
            </p>
            <AdvancedNutritionDetails
              preview={meal.nutritionPreview}
              showPer100g={showPer100g}
            />
            <button
              type="button"
              className="button secondary"
              onClick={() => openMeal(meal)}
            >
              View recipe
            </button>
          </article>
        ))}
      </section>
      {hasNutritionFilters &&
        meals.length > 0 &&
        visibleMeals.length === 0 && (
          <p role="status">
            No recipes match these limits with complete coverage for the
            selected nutrient filters.
          </p>
        )}

      <footer className="source-note">
        Recipe data and imagery:{" "}
        <a href="https://www.themealdb.com/" target="_blank" rel="noreferrer">
          TheMealDB
        </a>
        . Nutrition data:{" "}
        <a
          href="https://fineli.fi/fineli/en/open-data"
          target="_blank"
          rel="noreferrer"
        >
          Fineli (THL), release 20.0, CC BY 4.0
        </a>
        .
      </footer>
    </section>
  );
}
