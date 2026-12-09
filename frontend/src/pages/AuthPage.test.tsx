import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import App from "../App";

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 201 ? "Created" : "OK",
    json: async () => body,
  } as Response;
}

describe("account registration", () => {
  const fetchMock = vi.fn<typeof fetch>();
  const registeredSession = {
    account_type: "registered" as const,
    email: "cook@example.com",
    csrf_token: "registered-csrf-token",
    google_enabled: false,
  };

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation(async (input) => {
      const path = String(input);
      if (path.endsWith("/api/auth/session")) {
        return jsonResponse({
          account_type: "anonymous",
          email: null,
          csrf_token: "guest-csrf-token",
          google_enabled: false,
        });
      }
      if (path.endsWith("/api/auth/register")) {
        return jsonResponse(registeredSession, 201);
      }
      return jsonResponse([]);
    });
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("submits email/password with CSRF and opens the user's recipe list", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/signup"]}>
        <App />
      </MemoryRouter>,
    );

    await user.type(screen.getByLabelText("Email"), "cook@example.com");
    await user.type(
      screen.getByLabelText(/Password/),
      "a-very-long-password",
    );
    await user.click(screen.getByRole("button", { name: "Sign up" }));

    expect(await screen.findByText("No recipes yet.")).toBeVisible();
    await waitFor(() => {
      const registration = fetchMock.mock.calls.find(([url]) =>
        String(url).endsWith("/api/auth/register"),
      );
      expect(registration).toBeDefined();
      expect(new Headers(registration?.[1]?.headers).get("X-CSRF-Token")).toBe(
        "guest-csrf-token",
      );
    });
  });
});

describe("account login", () => {
  const fetchMock = vi.fn<typeof fetch>();
  const registeredSession = {
    account_type: "registered" as const,
    email: "cook@example.com",
    csrf_token: "registered-csrf-token",
    google_enabled: true,
  };

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
    fetchMock.mockImplementation(async (input) => {
      if (String(input).endsWith("/api/auth/session")) {
        return jsonResponse({
          account_type: "anonymous",
          email: null,
          csrf_token: "guest-csrf-token",
          google_enabled: true,
        });
      }
      if (String(input).endsWith("/api/auth/login")) {
        return jsonResponse(registeredSession);
      }
      return jsonResponse([]);
    });
  });

  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("shows Google sign-in and submits credentials with CSRF", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/login"]}>
        <App />
      </MemoryRouter>,
    );

    expect(
      await screen.findByRole("link", { name: "Continue with Google" }),
    ).toHaveAttribute("href", "/api/auth/google/login");
    await user.type(screen.getByLabelText("Email"), "cook@example.com");
    await user.type(screen.getByLabelText("Password"), "a-very-long-password");
    await user.click(screen.getByRole("button", { name: "Log in" }));

    expect(await screen.findByText("No recipes yet.")).toBeVisible();
    const login = fetchMock.mock.calls.find(([url]) =>
      String(url).endsWith("/api/auth/login"),
    );
    expect(login).toBeDefined();
    expect(new Headers(login?.[1]?.headers).get("X-CSRF-Token")).toBe(
      "guest-csrf-token",
    );
  });

  it("displays provider configuration and invalid-credential errors", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (input) => {
      if (String(input).endsWith("/api/auth/session")) {
        return jsonResponse({
          account_type: "anonymous",
          email: null,
          csrf_token: "guest-csrf-token",
          google_enabled: false,
        });
      }
      if (String(input).endsWith("/api/auth/login")) {
        return jsonResponse({ detail: "Invalid email or password" }, 401);
      }
      return jsonResponse([]);
    });
    render(
      <MemoryRouter initialEntries={["/login"]}>
        <App />
      </MemoryRouter>,
    );

    expect(
      await screen.findByText("Google sign-in is not configured."),
    ).toBeVisible();
    await user.type(screen.getByLabelText("Email"), "cook@example.com");
    await user.type(screen.getByLabelText("Password"), "wrong-password");
    await user.click(screen.getByRole("button", { name: "Log in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid email or password",
    );
    expect(screen.getByRole("button", { name: "Log in" })).toBeEnabled();
  });
});
