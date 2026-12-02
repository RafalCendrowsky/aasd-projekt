import pytest
from fastapi.testclient import TestClient

from skillpath.config import Settings
from skillpath.main import create_app


@pytest.fixture
def settings(tmp_path):
    return Settings(
        database_path=tmp_path / "skillpath.db",
        llm_provider="fake",
        llm_backoff_seconds=0,
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


BEHAVIOUR_PROFILE = {
    "declaredSkills": [
        {"name": "Python", "level": "advanced"},
        {"name": "SQL", "level": "intermediate"},
    ],
    "workExperience": {
        "industry": "IT",
        "roles": ["Software Developer"],
        "description": "Builds backend services and data pipelines.",
    },
    "interests": ["artificial intelligence", "data"],
    "motivations": ["continuous learning"],
}


def create_user(client: TestClient, **overrides):
    payload = {"userId": "user-1", **BEHAVIOUR_PROFILE}
    payload.update(overrides)
    response = client.post("/users", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def create_session(client: TestClient, user_id: str = "user-1") -> str:
    response = client.post(f"/users/{user_id}/sessions")
    assert response.status_code == 201, response.text
    return response.json()["sessionId"]
