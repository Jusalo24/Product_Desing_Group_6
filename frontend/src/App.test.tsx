import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import App from "./App";

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

describe("App routes", () => {
  const fetchMock = vi.fn<typeof fetch>();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation(async (input) =>
      String(input).includes("/api/auth/session")
        ? jsonResponse({
            account_type: "anonymous",
            email: null,
            csrf_token: "guest-csrf-token",
            google_enabled: false,
          })
        : jsonResponse([]),
    );
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("opens the homepage with example recipes and initializes guest auth", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: "Dinner tonight" })).toBeVisible();
    expect(screen.getByRole("searchbox", { name: "Search recipes" })).toBeVisible();
    expect(await screen.findByText(/guest account/i)).toBeVisible();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/session",
      expect.objectContaining({ credentials: "same-origin" }),
    );
  });

  it("searches from the header search box", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/my-recipes"]}>
        <App />
      </MemoryRouter>,
    );

    await user.type(
      screen.getByRole("searchbox", { name: "Search recipes" }),
      "chicken",
    );
    await user.click(screen.getByRole("button", { name: "Search" }));

    expect(
      await screen.findByRole("heading", { name: "Results for “chicken”" }),
    ).toBeVisible();
    const searchCall = fetchMock.mock.calls.find(([url]) =>
      String(url).includes("/api/meals/search"),
    );
    expect(
      new URL(String(searchCall?.[0]), window.location.origin).searchParams.get("q"),
    ).toBe(
      "chicken",
    );
  });

  it("keeps saved recipes and recipe creation available", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/my-recipes"]}>
        <App />
      </MemoryRouter>,
    );

    expect(await screen.findByText("No recipes yet.")).toBeVisible();
    await user.click(screen.getByRole("link", { name: "My recipes" }));
    expect(await screen.findByText("No recipes yet.")).toBeVisible();
    await user.click(screen.getByRole("link", { name: "New recipe" }));

    expect(screen.getByRole("heading", { name: "New recipe" })).toBeVisible();
    expect(screen.getByRole("link", { name: "Recipe App home" })).toHaveAttribute(
      "href",
      "/",
    );
  });

  it("keeps the meal-search route available", () => {
    render(
      <MemoryRouter initialEntries={["/meals/search"]}>
        <App />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: "Dinner tonight" })).toBeVisible();
  });

  it("returns to saved recipes after deleting a recipe", async () => {
    const user = userEvent.setup();
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    fetchMock.mockImplementation(async (input, init) => {
      const path = String(input);
      if (path.endsWith("/api/auth/session")) {
        return jsonResponse({
          account_type: "anonymous",
          email: null,
          csrf_token: "guest-csrf-token",
          google_enabled: false,
        });
      }
      if (path.endsWith("/api/recipes/1") && init?.method !== "DELETE") {
        return jsonResponse({
          id: 1,
          title: "Test recipe",
          description: "",
          instructions: "",
          prep_minutes: null,
          servings: null,
          created_at: "2026-01-01T00:00:00Z",
          ingredients: [],
        });
      }
      if (path.endsWith("/nutrition")) {
        return jsonResponse({ detail: "Nutrition has not been calculated" }, 404);
      }
      if (init?.method === "DELETE") {
        return jsonResponse(null, 204);
      }
      return jsonResponse([]);
    });

    render(
      <MemoryRouter initialEntries={["/recipes/1"]}>
        <App />
      </MemoryRouter>,
    );

    expect(await screen.findByRole("heading", { name: "Test recipe" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Delete" }));

    expect(confirm).toHaveBeenCalledWith("Delete this recipe?");
    expect(await screen.findByText("No recipes yet.")).toBeVisible();
  });

  it("signs out and replaces the registered navigation with guest actions", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (input) => {
      const path = String(input);
      if (path.endsWith("/api/auth/session")) {
        return jsonResponse({
          account_type: "registered",
          email: "cook@example.com",
          csrf_token: "registered-csrf-token",
          google_enabled: false,
        });
      }
      if (path.endsWith("/api/auth/logout")) {
        return jsonResponse({
          account_type: "anonymous",
          email: null,
          csrf_token: "new-guest-csrf-token",
          google_enabled: false,
        });
      }
      return jsonResponse([]);
    });

    render(
      <MemoryRouter initialEntries={["/my-recipes"]}>
        <App />
      </MemoryRouter>,
    );

    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(await screen.findByText(/guest account/i)).toBeVisible();
    expect(screen.getByRole("link", { name: "Log in" })).toBeVisible();
    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
    const logout = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/api/auth/logout"),
    );
    expect(new Headers(logout?.[1]?.headers).get("X-CSRF-Token")).toBe(
      "registered-csrf-token",
    );
  });
});
