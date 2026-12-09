import os

import httpx
import pytest


def test_existing_account_can_sign_in_view_recipes_and_sign_out() -> None:
    email = os.getenv("E2E_ACCOUNT_EMAIL")
    password = os.getenv("E2E_ACCOUNT_PASSWORD")
    if not email or not password:
        pytest.skip(
            "Set E2E_ACCOUNT_EMAIL and E2E_ACCOUNT_PASSWORD to run the authenticated E2E test."
        )

    base_url = os.getenv("E2E_API_BASE_URL", "http://127.0.0.1:8000")
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        guest_response = client.get("/api/auth/session")
        assert guest_response.status_code == 200
        guest_session = guest_response.json()
        assert guest_session["account_type"] == "anonymous"

        login_response = client.post(
            "/api/auth/login",
            json={"email": email, "password": password},
            headers={"X-CSRF-Token": guest_session["csrf_token"]},
        )
        assert login_response.status_code == 200, (
            f"Login failed with HTTP {login_response.status_code}."
        )
        account_session = login_response.json()

        try:
            assert account_session["account_type"] == "registered"
            assert account_session["email"].casefold() == email.strip().casefold()

            current_session = client.get("/api/auth/session")
            assert current_session.status_code == 200
            assert current_session.json()["account_type"] == "registered"

            recipes_response = client.get("/api/recipes")
            assert recipes_response.status_code == 200
            assert isinstance(recipes_response.json(), list)
        finally:
            logout_response = client.post(
                "/api/auth/logout",
                headers={"X-CSRF-Token": account_session["csrf_token"]},
            )
            assert logout_response.status_code == 200, (
                f"Logout failed with HTTP {logout_response.status_code}."
            )

        assert logout_response.json()["account_type"] == "anonymous"
        assert logout_response.json()["email"] is None

        final_session = client.get("/api/auth/session")
        assert final_session.status_code == 200
        assert final_session.json()["account_type"] == "anonymous"
