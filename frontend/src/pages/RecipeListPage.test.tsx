import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import RecipeListPage from "./RecipeListPage";
import type { Recipe } from "../types";

const sampleRecipes: Recipe[] = [
  {
    id: 1,
    title: "Pasta Carbonara",
    description: "Creamy classic",
    instructions: "Boil pasta.",
    prep_minutes: 25,
    servings: 2,
    created_at: "2026-01-01T10:00:00Z",
    ingredients: [
      { id: 1, name: "Spaghetti", amount: "200 g", quantity: 200, unit: "g" },
      { id: 2, name: "Egg", amount: "2 pcs", quantity: 110, unit: "g" },
    ],
    nutrition_summary: {
      energy_kcal: 720.4,
      protein_g: 28.6,
      status: "completed",
    },
  },
  {
    id: 2,
    title: "Apple Porridge",
    description: "Quick breakfast",
    instructions: "Simmer oats.",
    prep_minutes: 10,
    servings: 1,
    created_at: "2026-01-02T10:00:00Z",
    ingredients: [
      { id: 3, name: "Oats", amount: "60 g", quantity: 60, unit: "g" },
    ],
    nutrition_summary: {
      energy_kcal: 228,
      protein_g: 7.8,
      status: "partial",
    },
  },
  {
    id: 3,
    title: "Berry Smoothie",
    description: "",
    instructions: "Blend.",
    prep_minutes: null,
    servings: 1,
    created_at: "2026-01-03T10:00:00Z",
    ingredients: [
      { id: 4, name: "Blueberries", amount: "100 g", quantity: 100, unit: "g" },
    ],
    nutrition_summary: null,
  },
];

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: "OK",
    json: async () => body,
  } as Response;
}

describe("RecipeListPage", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockResolvedValue(jsonResponse(sampleRecipes));
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("displays nutrition summaries when available", async () => {
    render(
      <MemoryRouter>
        <RecipeListPage />
      </MemoryRouter>,
    );

    expect(await screen.findByText("720 kcal · 28.6 g protein")).toBeVisible();
    expect(screen.getByText("Partial: 228 kcal · 7.8 g protein")).toBeVisible();
    expect(screen.getByRole("heading", { name: "Berry Smoothie" })).toBeVisible();
  });

  it("filters recipes by title or ingredient and shows an empty search state", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <RecipeListPage />
      </MemoryRouter>,
    );

    await screen.findByRole("heading", { name: "Pasta Carbonara" });
    const searchInput = screen.getByRole("searchbox", {
      name: "Filter saved recipes",
    });

    await user.type(searchInput, "blueberries");
    expect(screen.getByRole("heading", { name: "Berry Smoothie" })).toBeVisible();
    expect(
      screen.queryByRole("heading", { name: "Pasta Carbonara" }),
    ).not.toBeInTheDocument();

    await user.clear(searchInput);
    await user.type(searchInput, "nonexistent");
    expect(
      screen.getByText("No saved recipes match your search."),
    ).toBeVisible();
  });

  it("sorts recipes by title and by prep time", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <RecipeListPage />
      </MemoryRouter>,
    );

    await screen.findByRole("heading", { name: "Pasta Carbonara" });
    const sortSelect = screen.getByRole("combobox", { name: "Sort recipes" });

    await user.selectOptions(sortSelect, "title");
    expect(
      screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent),
    ).toEqual(["Apple Porridge", "Berry Smoothie", "Pasta Carbonara"]);

    await user.selectOptions(sortSelect, "prep");
    expect(
      screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent),
    ).toEqual(["Apple Porridge", "Pasta Carbonara", "Berry Smoothie"]);
  });
});
