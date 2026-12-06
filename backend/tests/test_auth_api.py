from datetime import UTC, datetime, timedelta

import jwt
import pytest

import create_admin
import models
from config import get_settings
from security import JWT_ALGORITHM, create_access_token, verify_password

LOGIN_ERROR = "Nieprawidłowy e-mail lub hasło."
AUTH_REQUIRED = "Wymagane zalogowanie (brak, nieprawidłowy lub wygasły token)."
FORBIDDEN = "Brak uprawnień do tej operacji."


@pytest.fixture
def anonymous(client_as):
    return client_as(None)


def login(client, email, password):
    return client.post("/auth/login", data={"username": email, "password": password})


# --- Login and tokens ---


def test_login_returns_token_accepted_by_the_api(anonymous, add_user, test_password):
    add_user("steward")

    response = login(anonymous, "steward@example.com", test_password)

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    token = response.json()["access_token"]
    me = anonymous.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert (me.json()["email"], me.json()["role"]) == ("steward@example.com", "steward")
    assert "password" not in me.text


def test_login_ignores_email_case_and_whitespace(anonymous, add_user, test_password):
    add_user("viewer")

    assert login(anonymous, "  Viewer@Example.COM ", test_password).status_code == 200


@pytest.mark.parametrize(
    ("email", "password", "is_active"),
    [
        ("viewer@example.com", "zle-haslo", True),
        ("nieznany@example.com", None, True),
        ("viewer@example.com", None, False),
    ],
    ids=["wrong-password", "unknown-email", "inactive"],
)
def test_failed_login_gives_one_message(
    anonymous, add_user, test_password, email, password, is_active
):
    add_user("viewer", is_active=is_active)

    response = login(anonymous, email, password or test_password)

    assert response.status_code == 401
    assert response.json()["detail"] == LOGIN_ERROR
    assert response.headers["www-authenticate"] == "Bearer"


def forged_token(user_id: int, key: str | None = None, expires_in=timedelta(minutes=5)) -> str:
    payload = {"sub": str(user_id), "exp": datetime.now(UTC) + expires_in}
    return jwt.encode(payload, key or get_settings().jwt_secret_key, algorithm=JWT_ALGORITHM)


@pytest.mark.parametrize(
    "make_headers",
    [
        lambda user_id: {},
        lambda user_id: {"Authorization": "Bearer nie-jest-tokenem"},
        lambda user_id: {
            "Authorization": f"Bearer {forged_token(user_id, expires_in=timedelta(minutes=-1))}"
        },
        lambda user_id: {"Authorization": f"Bearer {forged_token(user_id, key='inny-klucz-' * 4)}"},
        lambda user_id: {"Authorization": f"Bearer {create_access_token(user_id + 1000)}"},
    ],
    ids=["missing", "malformed", "expired", "foreign-key", "unknown-user"],
)
def test_requests_without_valid_token_are_rejected(anonymous, add_user, make_headers):
    user_id = add_user("admin")

    response = anonymous.get("/connections/", headers=make_headers(user_id))

    assert response.status_code == 401
    assert response.json()["detail"] == AUTH_REQUIRED


def test_token_of_deactivated_user_is_rejected(anonymous, add_user, session_factory):
    user_id = add_user("admin")
    headers = {"Authorization": f"Bearer {create_access_token(user_id)}"}
    with session_factory() as db:
        db.get(models.User, user_id).is_active = False
        db.commit()

    assert anonymous.get("/auth/me", headers=headers).status_code == 401


def test_role_change_applies_to_existing_token(client_as, session_factory):
    steward = client_as("steward")
    with session_factory() as db:
        user = db.query(models.User).filter_by(email="steward@example.com").one()
        user.role = models.UserRole.VIEWER
        db.commit()

    assert steward.post("/rules/999/execute").status_code == 403


def test_login_is_the_only_public_endpoint(anonymous):
    for route in anonymous.app.routes:
        methods = getattr(route, "methods", set()) - {"HEAD"}
        path = getattr(route, "path", "")
        if path.startswith(("/docs", "/redoc", "/openapi")) or not methods:
            continue
        for method in methods:
            response = anonymous.request(method, path.replace("{", "").replace("}", ""))
            expected = 422 if path == "/auth/login" else 401
            assert response.status_code == expected, (method, path)


# --- Role permissions (ADR-026, ADR-037) ---

ADMIN_ONLY = [
    ("post", "/connections/"),
    ("delete", "/connections/999"),
    ("get", "/users/"),
    ("post", "/users/"),
    ("patch", "/users/999"),
    ("patch", "/connections/999"),
]
RULE_EDITORS = [
    ("post", "/connections/999/test"),
    ("post", "/rules/"),
    ("patch", "/rules/999"),
    ("delete", "/rules/999"),
    ("post", "/rules/999/execute"),
    ("get", "/connections/999/schema"),
    ("post", "/connections/999/profiling"),
    ("get", "/connections/999/profiling"),
    ("post", "/notifications/999/ack"),
]
EVERYONE = [
    ("get", "/connections/"),
    ("get", "/connections/999"),
    ("get", "/rules/"),
    ("get", "/rules/999"),
    ("get", "/rules/999/history"),
    ("get", "/connections/999/dashboard"),
    ("get", "/connections/999/dqs/trend"),
    ("get", "/connections/999/quality"),
    ("get", "/connections/999/executions"),
    ("get", "/auth/me"),
    ("get", "/notifications/"),
]


def call(client, method, path):
    # A body that fails validation is enough: authorization is checked before the body.
    return client.request(method, path, json={} if method in ("post", "patch") else None)


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY + RULE_EDITORS + EVERYONE)
def test_admin_may_call_every_endpoint(client_as, method, path):
    assert call(client_as("admin"), method, path).status_code not in (401, 403)


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY)
def test_steward_cannot_manage_users_or_connections(client_as, method, path):
    response = call(client_as("steward"), method, path)

    assert response.status_code == 403
    assert response.json()["detail"] == FORBIDDEN


@pytest.mark.parametrize(("method", "path"), RULE_EDITORS + EVERYONE)
def test_steward_may_manage_rules_and_read(client_as, method, path):
    assert call(client_as("steward"), method, path).status_code not in (401, 403)


@pytest.mark.parametrize(("method", "path"), ADMIN_ONLY + RULE_EDITORS)
def test_viewer_cannot_change_anything(client_as, method, path):
    assert call(client_as("viewer"), method, path).status_code == 403


@pytest.mark.parametrize(("method", "path"), EVERYONE)
def test_viewer_may_read(client_as, method, path):
    assert call(client_as("viewer"), method, path).status_code not in (401, 403)


# --- User management ---


def test_admin_creates_user_with_normalized_email(client, anonymous):
    response = client.post(
        "/users/",
        json={"email": " Nowy@Example.com ", "password": "dlugie-haslo", "role": "steward"},
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["email"], body["role"], body["is_active"]) == (
        "nowy@example.com",
        "steward",
        True,
    )
    assert "password" not in response.text
    assert login(anonymous, "nowy@example.com", "dlugie-haslo").status_code == 200


def test_duplicate_email_is_rejected(client):
    payload = {"email": "a@example.com", "password": "dlugie-haslo", "role": "viewer"}
    client.post("/users/", json=payload)

    response = client.post("/users/", json={**payload, "email": "A@example.com"})

    assert response.status_code == 409
    assert response.json()["detail"] == "Użytkownik o adresie a@example.com już istnieje."


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"email": "bez-malpy", "password": "dlugie-haslo", "role": "viewer"}, "e-mail"),
        ({"email": "a@example.com", "password": "krotkie", "role": "viewer"}, "password"),
        ({"email": "a@example.com", "password": "dlugie-haslo", "role": "owner"}, "role"),
    ],
)
def test_invalid_users_are_rejected(client, payload, message):
    response = client.post("/users/", json=payload)

    assert response.status_code == 422
    assert message in response.text


def test_list_users(client, add_user):
    add_user("viewer")

    emails = [user["email"] for user in client.get("/users/").json()]

    assert emails == ["admin@example.com", "viewer@example.com"]


def test_admin_changes_role_activity_and_password(client, add_user, session_factory):
    user_id = add_user("viewer")

    response = client.patch(
        f"/users/{user_id}",
        json={"role": "steward", "is_active": False, "password": "nowe-haslo-123"},
    )

    assert response.status_code == 200
    assert (response.json()["role"], response.json()["is_active"]) == ("steward", False)
    with session_factory() as db:
        assert verify_password(db.get(models.User, user_id).password_hash, "nowe-haslo-123")


@pytest.mark.parametrize(
    "changes",
    [{"role": None}, {"is_active": None}, {"password": "krotkie"}, {"email": "x@example.com"}],
)
def test_invalid_user_updates_are_rejected(client, add_user, changes):
    user_id = add_user("viewer")

    assert client.patch(f"/users/{user_id}", json=changes).status_code == 422


@pytest.mark.parametrize("changes", [{"role": "steward"}, {"is_active": False}])
def test_last_active_admin_cannot_be_demoted_or_deactivated(client, changes):
    admin_id = client.get("/auth/me").json()["id"]

    response = client.patch(f"/users/{admin_id}", json=changes)

    assert response.status_code == 409
    assert "ostatniego aktywnego administratora" in response.json()["detail"]


def test_admin_can_be_demoted_when_another_admin_exists(client, add_user):
    other_admin_id = add_user("admin", email="drugi@example.com")

    response = client.patch(f"/users/{other_admin_id}", json={"role": "viewer"})

    assert response.status_code == 200


def test_update_of_unknown_user_returns_404(client):
    response = client.patch("/users/999", json={"is_active": False})

    assert response.status_code == 404
    assert response.json()["detail"] == "Nie znaleziono takiego użytkownika"


# --- create_admin.py ---


@pytest.fixture
def cli(monkeypatch, session_factory):
    monkeypatch.setattr(create_admin, "SessionLocal", session_factory)

    def run(email, *passwords):
        answers = iter(passwords)
        monkeypatch.setattr(create_admin.getpass, "getpass", lambda prompt: next(answers))
        return create_admin.main(["--email", email])

    return run


def test_cli_creates_admin(cli, session_factory, capsys):
    assert cli("Szef@Example.com", "dlugie-haslo", "dlugie-haslo") == 0

    assert "Utworzono administratora szef@example.com" in capsys.readouterr().out
    with session_factory() as db:
        user = db.query(models.User).one()
        assert (user.email, user.role) == ("szef@example.com", models.UserRole.ADMIN)


@pytest.mark.parametrize(
    ("email", "passwords", "message"),
    [
        ("szef@example.com", ("dlugie-haslo", "inne-haslo"), "Hasła nie są takie same."),
        ("szef@example.com", ("krotkie", "krotkie"), "password:"),
        ("bez-malpy", ("dlugie-haslo", "dlugie-haslo"), "Nieprawidłowy adres e-mail."),
    ],
)
def test_cli_rejects_invalid_input(cli, capsys, email, passwords, message):
    assert cli(email, *passwords) == 1

    assert message in capsys.readouterr().err


def test_cli_rejects_existing_email(cli, add_user, capsys):
    add_user("viewer", email="szef@example.com")

    assert cli("szef@example.com", "dlugie-haslo", "dlugie-haslo") == 1

    assert "już istnieje" in capsys.readouterr().err
