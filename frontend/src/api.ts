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

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function extractErrorMessage(body: unknown, status: number, statusText?: string): string {
  if (isRecord(body)) {
    const { detail } = body;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (isRecord(detail) && typeof detail.message === "string" && detail.message.trim()) {
      return detail.message;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => (isRecord(item) && typeof item.msg === "string" ? item.msg : null))
        .filter((msg): msg is string => Boolean(msg));
      if (messages.length > 0) {
        return messages.join("; ");
      }
    }
  }
  return statusText ? `${status} ${statusText}` : `HTTP ${status}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body !== undefined && !headers.has("Content-Type")) {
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
    const body: unknown = await res.json().catch(() => null);
    throw new ApiError(extractErrorMessage(body, res.status, res.statusText), res.status);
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
  searchMeals: (query: string) =>
    request<unknown>(`/meals/search?q=${encodeURIComponent(query)}`),
  browseMeals: (letter = "a") =>
    request<unknown>(`/meals/browse?letter=${encodeURIComponent(letter)}`),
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
