import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import MealSearchPage from "./MealSearchPage";

const meal = {
  id: "52771",
  name: "Spicy Arrabiata Penne",
  category: "Vegetarian",
  area: "Italian",
  instructions: "Boil the pasta.\nPrepare the sauce.",
  imageUrl: "https://www.themealdb.com/images/media/meals/example.jpg",
  tags: ["Pasta"],
  sourceUrl: "https://example.com/recipe",
  youtubeUrl: "https://youtube.com/watch?v=example",
  creativeCommonsConfirmed: null,
  ingredients: [
    { name: "penne rigate", measure: "1 pound" },
    { name: "olive oil", measure: null },
  ],
  nutritionPreview: {
    energyKcal: 850,
    proteinG: 16.5,
    carbohydratesG: 100,
    fatG: 20,
    fiberG: 12,
    sugarsG: 8,
    saturatedFatG: 5,
    saltG: 2,
    completeFor: {
      energyKcal: true,
      proteinG: true,
      carbohydratesG: true,
      fatG: true,
      fiberG: true,
      sugarsG: true,
      saturatedFatG: true,
      saltG: true,
    },
    coverage: {
      total_ingredients: 2,
      included_ingredients: 2,
      negligible_ingredients: 0,
      ratio: 1,
    },
    status: "complete",
  },
};

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

function renderPage(path = "/?q=Arrabiata") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <MealSearchPage />
    </MemoryRouter>,
  );
}

describe("MealSearchPage", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockResolvedValue(jsonResponse([meal]));
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("searches meals and displays the returned recipe details", async () => {
    const user = userEvent.setup();
    const { container } = renderPage(`/?q=${encodeURIComponent("chicken & rice")}`);

    expect(await screen.findByRole("heading", { name: meal.name })).toBeVisible();
    await user.click(screen.getByText("Filter by nutrition"));
    expect(
      screen.getByText(/Estimate for whole recipe: 850 kcal/),
    ).toBeVisible();
    expect(screen.getByText(/16\.5 g protein/)).toBeVisible();
    expect(screen.getByText("No limit")).toBeVisible();
    expect(
      screen.getByLabelText("Minimum protein per recipe (g)"),
    ).toHaveAttribute("aria-valuetext", "No minimum");
    const [requestedUrl] = fetchMock.mock.calls[0];
    const parsedUrl = new URL(String(requestedUrl), window.location.origin);
    expect(parsedUrl.pathname).toBe("/api/meals/search");
    expect(parsedUrl.searchParams.get("q")).toBe(
      "chicken & rice",
    );

    await user.click(screen.getByRole("button", { name: "View recipe" }));

    expect(container.querySelector(".selected-meal")?.nextElementSibling).toBe(
      screen.getByRole("region", { name: "Search results" }),
    );
    expect(screen.getByText("1 pound penne rigate")).toBeVisible();
    expect(screen.getByText("olive oil")).toBeVisible();
    expect(screen.getByText(/Boil the pasta\./)).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Open recipe on TheMealDB" }),
    ).toHaveAttribute("href", "https://www.themealdb.com/meal/52771");
    expect(screen.getByRole("link", { name: "Original source" })).toHaveAttribute(
      "href",
      "https://example.com/recipe",
    );
    expect(screen.getByRole("link", { name: "Watch video tutorial" })).toHaveAttribute(
      "href",
      meal.youtubeUrl,
    );
  });

  it("shows a no-results message when the API returns no meals", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([]));
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No recipes found.",
    );
  });

  it("filters by whole-recipe nutrition and excludes partial estimates", async () => {
    const highProteinMeal = {
      ...meal,
      id: "52772",
      name: "High Protein Penne",
      nutritionPreview: {
        ...meal.nutritionPreview,
        energyKcal: 550,
        proteinG: 35,
      },
    };
    const partialMeal = {
      ...meal,
      id: "52773",
      name: "Partially Matched Penne",
      nutritionPreview: {
        ...meal.nutritionPreview,
        energyKcal: 300,
        proteinG: 50,
        completeFor: {
          ...meal.nutritionPreview.completeFor,
          energyKcal: false,
          proteinG: false,
        },
        coverage: {
          ...meal.nutritionPreview.coverage,
          included_ingredients: 1,
          ratio: 0.5,
        },
        status: "partial" as const,
      },
    };
    fetchMock.mockResolvedValueOnce(
      jsonResponse([meal, highProteinMeal, partialMeal]),
    );
    renderPage();

    await screen.findByRole("heading", { name: meal.name });
    const user = userEvent.setup();
    await user.click(screen.getByText("Filter by nutrition"));
    expect(
      screen.getByText(/Partial estimate for whole recipe/),
    ).toBeVisible();
    fireEvent.change(
      screen.getByLabelText("Maximum calories per recipe"),
      { target: { value: "600" } },
    );
    fireEvent.change(
      screen.getByLabelText("Minimum protein per recipe (g)"),
      { target: { value: "30" } },
    );
    expect(screen.getByText("≤ 600 kcal")).toBeVisible();
    expect(screen.getByText("≥ 30 g")).toBeVisible();
    expect(screen.getByText("Filter by nutrition (2 active)")).toBeVisible();

    expect(
      screen.getByRole("heading", { name: highProteinMeal.name }),
    ).toBeVisible();
    expect(
      screen.queryByRole("heading", { name: meal.name }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: partialMeal.name }),
    ).not.toBeInTheDocument();
  });

  it("filters by advanced nutrients using that nutrient's own coverage", async () => {
    const highFiberMeal = {
      ...meal,
      id: "52774",
      name: "High Fiber Penne",
      nutritionPreview: {
        ...meal.nutritionPreview,
        proteinG: null,
        fiberG: 25,
        completeFor: {
          ...meal.nutritionPreview.completeFor,
          proteinG: false,
        },
        coverage: {
          ...meal.nutritionPreview.coverage,
          included_ingredients: 1,
          ratio: 0.5,
        },
        status: "partial" as const,
      },
    };
    const incompleteFiberMeal = {
      ...meal,
      id: "52775",
      name: "Incomplete Fiber Data",
      nutritionPreview: {
        ...meal.nutritionPreview,
        fiberG: 50,
        completeFor: {
          ...meal.nutritionPreview.completeFor,
          fiberG: false,
        },
      },
    };
    fetchMock.mockResolvedValueOnce(
      jsonResponse([meal, highFiberMeal, incompleteFiberMeal]),
    );
    renderPage();
    const user = userEvent.setup();

    await screen.findByRole("heading", { name: meal.name });
    await user.click(screen.getByText("Filter by nutrition"));
    fireEvent.change(
      screen.getByLabelText("Minimum fiber per recipe"),
      { target: { value: "20" } },
    );

    expect(screen.getByText("≥ 20 g")).toBeVisible();
    expect(screen.getByText("Filter by nutrition (1 active)")).toBeVisible();
    expect(
      screen.getByRole("heading", { name: highFiberMeal.name }),
    ).toBeVisible();
    expect(
      screen.queryByRole("heading", { name: meal.name }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: incompleteFiberMeal.name }),
    ).not.toBeInTheDocument();
    await user.click(screen.getByText("Advanced nutrition details"));
    expect(screen.getByText("Fiber: 25 g")).toBeVisible();
  });

  it("saves the selected meal and navigates to its recipe", async () => {
    const savedRecipe = { id: 17 };
    fetchMock
      .mockResolvedValueOnce(jsonResponse([meal]))
      .mockResolvedValueOnce(jsonResponse(savedRecipe, 201));
    render(
      <MemoryRouter initialEntries={["/?q=Arrabiata"]}>
        <Routes>
          <Route path="/" element={<MealSearchPage />} />
          <Route path="/recipes/:id" element={<p>Saved recipe page</p>} />
        </Routes>
      </MemoryRouter>,
    );
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "View recipe" }));
    await user.click(screen.getByRole("button", { name: "Save recipe for nutrition" }));

    expect(await screen.findByText("Saved recipe page")).toBeVisible();
    expect(String(fetchMock.mock.calls[1][0])).toBe(
      "/api/external-recipes/id/52771/import",
    );
  });

  it("shows example recipes without making a request when there is no query", () => {
    renderPage("/");

    expect(screen.getByRole("heading", { name: "Dinner tonight" })).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Spicy Arrabiata Penne" }),
    ).toHaveAttribute("href", "/?q=Arrabiata");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows a useful error when the backend rejects the search", async () => {
    fetchMock.mockResolvedValueOnce(
      jsonResponse(
        {
          detail: {
            code: "external_provider_unavailable",
            message: "External recipe provider unavailable",
          },
        },
        502,
      ),
    );
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Recipe search failed: External recipe provider unavailable",
    );
  });

  it("rejects malformed meal data", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse([{ id: "incomplete" }]));
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "TheMealDB returned an unexpected response.",
    );
  });

  it("shows a loading message while the request is pending", async () => {
    let resolveResponse!: (response: Response) => void;
    fetchMock.mockReturnValueOnce(
      new Promise<Response>((resolve) => {
        resolveResponse = resolve;
      }),
    );
    renderPage();

    expect(await screen.findByRole("status")).toHaveTextContent("Loading...");
    resolveResponse(jsonResponse([]));
    await waitFor(() => {
      expect(screen.queryByRole("status")).not.toBeInTheDocument();
    });
  });

  it("focuses the selected recipe panel, closes it, and resets filters on demand", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByRole("button", { name: "View recipe" }));
    const selectedRegion = screen.getByRole("region", { name: meal.name });
    expect(selectedRegion.querySelector("#selected-meal-title")).toHaveFocus();

    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(
      screen.queryByRole("region", { name: meal.name }),
    ).not.toBeInTheDocument();

    await user.click(screen.getByText("Filter by nutrition"));
    fireEvent.change(
      screen.getByLabelText("Maximum calories per recipe"),
      { target: { value: "500" } },
    );
    expect(screen.getByText("Filter by nutrition (1 active)")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Reset filters" }));
    expect(screen.getByText("Filter by nutrition")).toBeVisible();
    expect(screen.getByText("No limit")).toBeVisible();
  });

  it("toggles nutrition display between whole recipe and per 100 g", async () => {
    const user = userEvent.setup();
    fetchMock.mockResolvedValueOnce(
      jsonResponse([
        {
          ...meal,
          nutritionPreview: {
            ...meal.nutritionPreview,
            totalGrams: 500,
          },
        },
      ]),
    );
    renderPage();

    expect(
      await screen.findByText(/Estimate for whole recipe: 850 kcal · 16\.5 g protein/),
    ).toBeVisible();

    const toggle = screen.getByRole("button", { name: "Show nutrition per 100 g" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByText(/Estimate per 100 g: 170 kcal · 3\.3 g protein/),
    ).toBeVisible();

    await user.click(screen.getByText("Advanced nutrition details (per 100 g)"));
    expect(screen.getByText("Carbohydrates: 20 g / 100 g")).toBeVisible();
    expect(screen.getByText("Total fat: 4 g / 100 g")).toBeVisible();

    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(
      screen.getByText(/Estimate for whole recipe: 850 kcal · 16\.5 g protein/),
    ).toBeVisible();
  });

  it("browses recipes by letter in browse mode", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/meals/search"]}>
        <MealSearchPage browseMode />
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: meal.name })).toBeVisible();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/meals/browse?letter=a",
      expect.any(Object),
    );

    await user.click(screen.getByRole("button", { name: "B" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/meals/browse?letter=b",
        expect.any(Object),
      );
    });
  });
});
