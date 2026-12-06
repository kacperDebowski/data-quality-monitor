from fastapi.testclient import TestClient

from main import app

# The client is not used as a context manager, so the lifespan (create_all, scheduler)
# does not run and no database or broker is needed.
client = TestClient(app)


def preflight(origin: str):
    return client.options(
        "/connections/",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )


def test_preflight_from_allowed_origin():
    response = preflight("http://localhost:5173")

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_preflight_from_disallowed_origin():
    response = preflight("http://evil.example.com")

    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
