import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import type { Recipe, RecipeNutritionSummary } from "../types";

type SortOption = "newest" | "title" | "prep";

function formatNutritionSummary(
  summary: RecipeNutritionSummary | null | undefined,
): string | null {
  if (!summary || summary.status === "unavailable") return null;
  const parts: string[] = [];
  if (summary.energy_kcal != null) {
    parts.push(`${Math.round(summary.energy_kcal)} kcal`);
  }
  if (summary.protein_g != null) {
    parts.push(`${Number(summary.protein_g.toFixed(1))} g protein`);
  }
  if (parts.length === 0) return null;
  const prefix = summary.status === "partial" ? "Partial: " : "";
  return `${prefix}${parts.join(" · ")}`;
}

export default function RecipeListPage() {
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<SortOption>("newest");

  useEffect(() => {
    api
      .listRecipes()
      .then(setRecipes)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  const visibleRecipes = useMemo(() => {
    const term = search.trim().toLowerCase();
    const filtered = term
      ? recipes.filter((recipe) => {
          if (recipe.title.toLowerCase().includes(term)) return true;
          if (recipe.description.toLowerCase().includes(term)) return true;
          return recipe.ingredients.some((ingredient) =>
            ingredient.name.toLowerCase().includes(term),
          );
        })
      : recipes;

    return [...filtered].sort((a, b) => {
      if (sortBy === "title") {
        return a.title.localeCompare(b.title);
      }
      if (sortBy === "prep") {
        const prepA = a.prep_minutes ?? Number.POSITIVE_INFINITY;
        const prepB = b.prep_minutes ?? Number.POSITIVE_INFINITY;
        if (prepA !== prepB) return prepA - prepB;
        return a.title.localeCompare(b.title);
      }
      return b.created_at.localeCompare(a.created_at);
    });
  }, [recipes, search, sortBy]);

  let content;
  if (loading) {
    content = <p className="empty-state">Loading…</p>;
  } else if (error) {
    content = <p className="error">Could not load recipes: {error}</p>;
  } else if (recipes.length === 0) {
    content = (
      <p className="empty-state">
        No recipes yet. <Link to="/new">Add the first one!</Link>
      </p>
    );
  } else {
    content = (
      <>
        <div className="recipe-list-controls">
          <input
            type="search"
            className="recipe-list-search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Filter by title or ingredient"
            aria-label="Filter saved recipes"
          />
          <label className="recipe-list-sort">
            <span>Sort by</span>
            <select
              value={sortBy}
              onChange={(event) => setSortBy(event.target.value as SortOption)}
              aria-label="Sort recipes"
            >
              <option value="newest">Newest first</option>
              <option value="title">Title (A–Z)</option>
              <option value="prep">Prep time (shortest)</option>
            </select>
          </label>
        </div>
        {visibleRecipes.length === 0 ? (
          <p className="empty-state">No saved recipes match your search.</p>
        ) : (
          <div className="grid">
            {visibleRecipes.map((r) => {
              const nutritionText = formatNutritionSummary(r.nutrition_summary);
              return (
                <Link key={r.id} to={`/recipes/${r.id}`} className="card">
                  <h2>{r.title}</h2>
                  {r.description && <p>{r.description}</p>}
                  {(r.prep_minutes != null || r.servings != null) && (
                    <small>
                      {r.prep_minutes != null && `${r.prep_minutes} min`}
                      {r.prep_minutes != null && r.servings != null && " · "}
                      {r.servings != null && `${r.servings} servings`}
                    </small>
                  )}
                  {nutritionText && (
                    <small className="card__nutrition">{nutritionText}</small>
                  )}
                </Link>
              );
            })}
          </div>
        )}
      </>
    );
  }

  return (
    <section>
      <h1 className="section-title">
        <span>My recipes</span>
      </h1>
      {content}
    </section>
  );
}
