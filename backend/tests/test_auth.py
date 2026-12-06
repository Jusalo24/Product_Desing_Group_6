import httpx
import pytest
from fastapi.testclient import TestClient
from authlib.integrations.base_client.errors import OAuthError

from app import models
from app.database import ensure_recipe_ownership_ready
from app.scripts import bootstrap_legacy_owner
from app.scripts.bootstrap_legacy_owner import assign_legacy_recipes
from app.routers import auth as auth_router


def _register(client: TestClient, email: str = "cook@example.com") -> dict:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "a-very-long-password"},
    )
    assert response.status_code == 201
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return response.json()


def test_guest_recipes_are_private_to_the_guest_session(client: TestClient) -> None:
    created = client.post(
        "/api/recipes",
        json={"title": "Guest soup", "ingredients": [{"name": "Tomato"}]},
    )
    assert created.status_code == 201
    recipe_id = created.json()["id"]

    other_guest = TestClient(client.app)
    with other_guest:
        other_session = other_guest.get("/api/auth/session")
        other_guest.headers["X-CSRF-Token"] = other_session.json()["csrf_token"]
        assert other_guest.get("/api/recipes").json() == []
        assert other_guest.get(f"/api/recipes/{recipe_id}").status_code == 404
        assert other_guest.delete(f"/api/recipes/{recipe_id}").status_code == 404
        assert (
            other_guest.post(f"/api/recipes/{recipe_id}/nutrition/recalculate").status_code
            == 404
        )

    assert [item["id"] for item in client.get("/api/recipes").json()] == [recipe_id]


def test_register_transfers_guest_recipes_and_logout_starts_new_guest(
    client: TestClient,
) -> None:
    created = client.post(
        "/api/recipes",
        json={"title": "Guest pasta", "ingredients": [{"name": "Pasta"}]},
    )
    assert created.status_code == 201
    recipe_id = created.json()["id"]

    account = _register(client)
    assert account["account_type"] == "registered"
    assert account["email"] == "cook@example.com"
    assert [item["id"] for item in client.get("/api/recipes").json()] == [recipe_id]

    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert logout.json()["account_type"] == "anonymous"
    client.headers["X-CSRF-Token"] = logout.json()["csrf_token"]
    assert client.get("/api/recipes").json() == []
    assert client.get(f"/api/recipes/{recipe_id}").status_code == 404


def test_email_password_login_creates_a_registered_session(
    client: TestClient,
) -> None:
    _register(client)
    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    client.headers["X-CSRF-Token"] = logout.json()["csrf_token"]

    response = client.post(
        "/api/auth/login",
        json={"email": "COOK@example.com", "password": "a-very-long-password"},
    )

    assert response.status_code == 200
    assert response.json()["account_type"] == "registered"
    assert response.json()["email"] == "cook@example.com"


def test_invalid_password_does_not_authenticate(client: TestClient) -> None:
    _register(client)
    logout = client.post("/api/auth/logout")
    client.headers["X-CSRF-Token"] = logout.json()["csrf_token"]

    response = client.post(
        "/api/auth/login",
        json={"email": "cook@example.com", "password": "incorrect-password"},
    )

    assert response.status_code == 401
    assert client.get("/api/auth/session").json()["account_type"] == "anonymous"


def test_auth_mutations_require_the_current_csrf_token(
    client: TestClient,
) -> None:
    response = client.post(
        "/api/auth/register",
        json={"email": "cook@example.com", "password": "a-very-long-password"},
        headers={"X-CSRF-Token": "invalid"},
    )

    assert response.status_code == 403
    assert client.get("/api/recipes").json() == []


def test_guest_session_cookie_is_http_only_and_mutations_require_csrf(
    client: TestClient,
) -> None:
    cookie = next(
        header
        for header in client.cookies.jar
        if header.name == "recipe_session"
    )
    assert cookie.has_nonstandard_attr("HttpOnly")

    response = client.post(
        "/api/recipes",
        json={"title": "Blocked recipe", "ingredients": []},
        headers={"X-CSRF-Token": "invalid"},
    )
    assert response.status_code == 403
    assert client.get("/api/recipes").json() == []


def test_google_callback_links_verified_identity_and_transfers_guest_recipes(
    client: TestClient,
    monkeypatch,
) -> None:
    created = client.post(
        "/api/recipes",
        json={"title": "Google guest recipe", "ingredients": []},
    )
    assert created.status_code == 201
    recipe_id = created.json()["id"]

    class GoogleClient:
        async def authorize_access_token(self, request):
            return {
                "userinfo": {
                    "sub": "google-user-123",
                    "email": "cook@example.com",
                    "email_verified": True,
                }
            }

    monkeypatch.setattr(auth_router, "_google_client", lambda: GoogleClient())
    callback = client.get("/api/auth/google/callback", follow_redirects=False)

    assert callback.status_code == 307
    assert callback.headers["location"] == "http://localhost:5173/?auth=success"
    assert client.get("/api/auth/session").json()["email"] == "cook@example.com"
    assert [item["id"] for item in client.get("/api/recipes").json()] == [recipe_id]


def test_google_login_redirects_to_the_provider_and_keeps_guest_cookie(
    client: TestClient,
    monkeypatch,
) -> None:
    from fastapi.responses import RedirectResponse

    class GoogleClient:
        async def authorize_redirect(self, request, redirect_uri):
            assert redirect_uri == "http://localhost:8000/api/auth/google/callback"
            return RedirectResponse("https://accounts.google.test/authorize")

    monkeypatch.setattr(auth_router, "_google_client", lambda: GoogleClient())

    response = client.get("/api/auth/google/login", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "https://accounts.google.test/authorize"
    assert "recipe_session=" in response.headers["set-cookie"]


def test_google_verified_email_links_to_existing_password_account(
    client: TestClient,
    monkeypatch,
) -> None:
    account = _register(client)
    created = client.post(
        "/api/recipes",
        json={"title": "Existing account recipe", "ingredients": []},
    )
    assert created.status_code == 201

    class GoogleClient:
        async def authorize_access_token(self, request):
            return {
                "userinfo": {
                    "sub": "google-user-existing",
                    "email": "COOK@example.com",
                    "email_verified": True,
                }
            }

    monkeypatch.setattr(auth_router, "_google_client", lambda: GoogleClient())
    callback = client.get("/api/auth/google/callback", follow_redirects=False)

    assert callback.status_code == 307
    session = client.get("/api/auth/session").json()
    assert session["email"] == account["email"]
    assert [item["id"] for item in client.get("/api/recipes").json()] == [
        created.json()["id"]
    ]


@pytest.mark.parametrize(
    ("userinfo", "detail"),
    [
        (None, "Google did not return verified account details"),
        (
            {
                "sub": "google-user-unverified",
                "email": "cook@example.com",
                "email_verified": False,
            },
            "Google did not return a verified email",
        ),
        (
            {"email": "cook@example.com", "email_verified": True},
            "Google did not return a verified email",
        ),
    ],
)
def test_google_callback_rejects_missing_or_unverified_identity_claims(
    client: TestClient,
    monkeypatch,
    userinfo,
    detail: str,
) -> None:
    class GoogleClient:
        async def authorize_access_token(self, request):
            return {"userinfo": userinfo}

    monkeypatch.setattr(auth_router, "_google_client", lambda: GoogleClient())

    response = client.get("/api/auth/google/callback")

    assert response.status_code == 400
    assert response.json()["detail"] == detail
    assert client.get("/api/auth/session").json()["account_type"] == "anonymous"


def test_google_login_reports_provider_network_failure(
    client: TestClient,
    monkeypatch,
) -> None:
    class GoogleClient:
        async def authorize_redirect(self, request, redirect_uri):
            raise httpx.ConnectError("provider unavailable")

    monkeypatch.setattr(auth_router, "_google_client", lambda: GoogleClient())

    response = client.get("/api/auth/google/login")

    assert response.status_code == 502
    assert response.json()["detail"] == "Google sign-in is temporarily unavailable"


def test_google_callback_reports_token_exchange_network_failure(
    client: TestClient,
    monkeypatch,
) -> None:
    class GoogleClient:
        async def authorize_access_token(self, request):
            raise httpx.ConnectError("provider unavailable")

    monkeypatch.setattr(auth_router, "_google_client", lambda: GoogleClient())

    response = client.get("/api/auth/google/callback")

    assert response.status_code == 502
    assert response.json()["detail"] == "Google sign-in is temporarily unavailable"


def test_google_callback_rejects_a_different_identity_for_linked_email(
    client: TestClient,
    db_session,
    monkeypatch,
) -> None:
    account = _register(client)
    user = db_session.query(models.User).filter_by(email=account["email"]).one()
    db_session.add(
        models.OAuthIdentity(
            user_id=user.id,
            provider="google",
            subject="already-linked-google-user",
        )
    )
    db_session.commit()

    class GoogleClient:
        async def authorize_access_token(self, request):
            return {
                "userinfo": {
                    "sub": "different-google-user",
                    "email": account["email"],
                    "email_verified": True,
                }
            }

    monkeypatch.setattr(auth_router, "_google_client", lambda: GoogleClient())

    response = client.get("/api/auth/google/callback")

    assert response.status_code == 409
    assert "different Google account" in response.json()["detail"]


def test_google_login_is_explicitly_unavailable_without_provider_configuration(
    client: TestClient,
) -> None:
    response = client.get("/api/auth/google/login", follow_redirects=False)

    assert response.status_code == 503
    assert response.json()["detail"] == "Google sign-in is not configured"


def test_legacy_owner_bootstrap_assigns_existing_recipes(
    client: TestClient,
    db_session,
) -> None:
    created = client.post(
        "/api/recipes",
        json={"title": "Old recipe", "ingredients": []},
    )
    recipe_id = created.json()["id"]
    recipe = db_session.get(models.Recipe, recipe_id)
    recipe.owner_id = None
    owner = models.User(
        account_type="registered",
        email="legacy-owner@example.com",
        password_hash="already-provisioned",
    )
    db_session.add(owner)
    db_session.flush()
    db_session.commit()

    with pytest.raises(RuntimeError, match="ownership migration is incomplete"):
        ensure_recipe_ownership_ready(db_session.get_bind())

    assign_legacy_recipes(db_session, owner.id)
    db_session.commit()

    assert db_session.get(models.Recipe, recipe_id).owner_id == owner.id
    ensure_recipe_ownership_ready(db_session.get_bind())


def test_legacy_owner_bootstrap_requires_email_configuration(monkeypatch) -> None:
    monkeypatch.setattr(bootstrap_legacy_owner.settings, "legacy_owner_email", None)

    with pytest.raises(RuntimeError, match="Set LEGACY_OWNER_EMAIL"):
        bootstrap_legacy_owner.main()
