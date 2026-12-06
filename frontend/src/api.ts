import type {
  AuthCredentials,
  AuthSession,
  FineliFood,
  Ingredient,
  NutritionResponse,
  Recipe,
  RecipeCreate,
  RecipeIngredientsUpdate,
} from "./types";

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null) {
  csrfToken = token;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const method = (init?.method ?? "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method) && csrfToken) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  const res = await fetch(`/api${path}`, {
    ...init,
    headers,
    credentials: "same-origin",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body?.detail;
    const message =
      typeof detail === "string" ? detail : `${res.status} ${res.statusText}`;
    throw new Error(message);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const api = {
  getAuthSession: () => request<AuthSession>("/auth/session"),
  register: (data: AuthCredentials) =>
    request<AuthSession>("/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  login: (data: AuthCredentials) =>
    request<AuthSession>("/auth/login", {
      method: "POST",
      body: JSON.stringify(data),
    }),
  logout: () => request<AuthSession>("/auth/logout", { method: "POST" }),
  searchIngredients: (query: string) =>
    request<FineliFood[]>(`/ingredients/search?q=${encodeURIComponent(query)}`),
  suggestIngredients: (query: string) => {
    const params = new URLSearchParams({ q: query });
    return request<FineliFood[]>(`/ingredients/suggestions?${params.toString()}`);
  },
  importExternalRecipe: (externalId: string) =>
    request<Recipe>(`/external-recipes/id/${encodeURIComponent(externalId)}/import`, {
      method: "POST",
    }),
  listRecipes: () => request<Recipe[]>("/recipes"),
  getRecipe: (id: number) => request<Recipe>(`/recipes/${id}`),
  createRecipe: (data: RecipeCreate) =>
    request<Recipe>("/recipes", { method: "POST", body: JSON.stringify(data) }),
  updateIngredients: (id: number, data: RecipeIngredientsUpdate) =>
    request<Recipe>(`/recipes/${id}/ingredients`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  matchIngredient: (recipeId: number, ingredientId: number, fineliId: string) =>
    request<Ingredient>(
      `/recipes/${recipeId}/ingredients/${ingredientId}/nutrition-source`,
      { method: "PUT", body: JSON.stringify({ fineli_id: fineliId }) },
    ),
  autoMatchIngredients: (recipeId: number) =>
    request<Recipe>(`/recipes/${recipeId}/ingredients/auto-match`, {
      method: "POST",
    }),
  getNutrition: (id: number) => request<NutritionResponse>(`/recipes/${id}/nutrition`),
  recalculateNutrition: (id: number) =>
    request<NutritionResponse>(`/recipes/${id}/nutrition/recalculate`, { method: "POST" }),
  deleteRecipe: (id: number) => request<void>(`/recipes/${id}`, { method: "DELETE" }),
};
