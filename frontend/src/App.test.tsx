import { cleanup, render, screen, within } from "@testing-library/react";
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

  it("routes guest account access to signup", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/"]}>
        <App />
      </MemoryRouter>,
    );

    expect(screen.getByRole("heading", { name: "Dinner tonight" })).toBeVisible();
    expect(screen.getByRole("searchbox", { name: "Search recipes" })).toBeVisible();
    expect(await screen.findByText(/guest account/i)).toBeVisible();
    const navigation = within(
      screen.getByRole("navigation", { name: "Main navigation" }),
    );
    expect(navigation.getByRole("link", { name: "Account" })).toBeVisible();
    expect(navigation.queryByRole("link", { name: "Log in" })).not.toBeInTheDocument();
    expect(navigation.queryByRole("link", { name: "Sign up" })).not.toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/auth/session",
      expect.objectContaining({ credentials: "same-origin" }),
    );

    await user.click(screen.getByRole("link", { name: "Account" }));
    expect(
      await screen.findByRole("heading", { name: "Create an account" }),
    ).toBeVisible();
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

  it("loads browsable recipes on the browse route", async () => {
    render(
      <MemoryRouter initialEntries={["/meals/search"]}>
        <App />
      </MemoryRouter>,
    );

    expect(
      screen.getByRole("heading", { name: "Browse recipes" }),
    ).toBeVisible();
    expect(
      screen.getByRole("navigation", { name: "Browse by letter" }),
    ).toBeVisible();
    const browseCall = fetchMock.mock.calls.find(([url]) =>
      String(url).includes("/api/meals/browse"),
    );
    expect(browseCall?.[0]).toBe("/api/meals/browse?letter=a");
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

  it("opens the registered account page and signs out to signup", async () => {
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

    await user.click(await screen.findByRole("link", { name: "Account" }));
    expect(await screen.findByRole("heading", { name: "Your account" })).toBeVisible();
    expect(screen.getByText("cook@example.com")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Sign out" }));

    expect(
      await screen.findByRole("heading", { name: "Create an account" }),
    ).toBeVisible();
    const navigation = within(
      screen.getByRole("navigation", { name: "Main navigation" }),
    );
    expect(navigation.getByRole("link", { name: "Account" })).toBeVisible();
    expect(navigation.queryByRole("link", { name: "Log in" })).not.toBeInTheDocument();
    const logout = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/api/auth/logout"),
    );
    expect(new Headers(logout?.[1]?.headers).get("X-CSRF-Token")).toBe(
      "registered-csrf-token",
    );
  });
});
