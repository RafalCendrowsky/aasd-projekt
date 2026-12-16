import json

import pytest
from fastapi.testclient import TestClient

from skillpath.config import Settings
from skillpath.main import create_app
from tests.conftest import create_session, create_user


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "llmProvider": "fake",
        "appName": "SkillPath API",
    }


def test_full_discovery_flow(client):
    user = create_user(client)
    assert user["profileVersion"] == 1
    session_id = create_session(client)

    message = client.post(
        f"/sessions/{session_id}/messages",
        json={"message": "I want to explore options", "goalKnown": False},
    )
    assert message.status_code == 200
    payload = message.json()
    assert payload["stage"] == "AWAITING_DIRECTION"
    assert payload["status"] == "COMPLETED"
    names = {item["name"].strip().casefold() for item in payload["candidateDirections"]}
    assert len(names) >= 6
    direction = payload["candidateDirections"][0]["name"]

    selected = client.post(
        f"/sessions/{session_id}/direction",
        json={"direction": direction},
    )
    assert selected.status_code == 200
    assert selected.json()["stage"] == "AWAITING_FORMAT"

    completed = client.post(
        f"/sessions/{session_id}/support-format",
        json={"supportFormat": "ROADMAP"},
    )
    assert completed.status_code == 200
    result = completed.json()
    assert result["stage"] == "COMPLETED"
    assert result["recommendation"]["status"] == "COMPLETED"
    assert len(result["recommendation"]["roadmap"]) >= 3
    assert direction in result["reply"]

    profile = client.get("/users/user-1/profile").json()
    assert profile["profileVersion"] >= 3
    assert profile["selectedDirection"]["name"] == direction
    assert profile["selectedDirection"]["status"] == "CONFIRMED"
    assert profile["supportFormat"] == "ROADMAP"
    assert profile["reports"]["recommendation"] is not None

    reports = client.get(f"/sessions/{session_id}/reports")
    assert reports.status_code == 200
    agents = [item["agent"] for item in reports.json()]
    assert "interest" in agents
    assert "competency" in agents
    assert "recommendation" in agents


def test_known_target_flow_completes_in_one_turn(client):
    create_user(client)
    session_id = create_session(client)
    response = client.post(
        f"/sessions/{session_id}/messages",
        json={
            "message": "I already know my target",
            "goalKnown": True,
            "targetDirection": "Backend engineering",
            "supportFormat": "STUDY_PLAN",
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["stage"] == "COMPLETED"
    assert payload["interestReport"] is None
    assert payload["recommendation"]["status"] == "COMPLETED"
    assert payload["selectedDirection"] == "Backend engineering"


def test_summary_only_profile_is_available_to_all_agents(client):
    summary = "I build Java services and enjoy working with environmental data."
    create_user(
        client,
        careerSummary=summary,
        declaredSkills=[],
        workExperience={"industry": None, "roles": [], "description": None},
        interests=[],
        motivations=[],
    )
    assert client.get("/users/user-1/profile").json()["careerSummary"] == summary
    session_id = create_session(client)
    discovery = client.post(
        f"/sessions/{session_id}/messages",
        json={"message": "explore", "goalKnown": False},
    ).json()
    assert discovery["stage"] == "AWAITING_DIRECTION"
    assert len(discovery["candidateDirections"]) >= 6
    assert discovery["competencyReport"]["declaredSkills"] == []

    client.post(
        f"/sessions/{session_id}/direction",
        json={"direction": discovery["candidateDirections"][0]["name"]},
    )
    completed = client.post(
        f"/sessions/{session_id}/support-format",
        json={"supportFormat": "ROADMAP"},
    ).json()
    assert completed["stage"] == "COMPLETED"
    calls = client.app.state.llm.calls
    for action in ("interest", "competency", "recommendation"):
        matching = [call for call in calls if call.action == action]
        assert matching
        for call in matching:
            context = json.loads(call.user_prompt.split("CONTEXT:\n", 1)[1])
            assert context["careerSummary"] == summary


def test_summary_can_be_edited_and_cleared_without_changing_other_fields(client):
    profile = create_user(client, careerSummary="Original summary")
    user_id = profile["userId"]
    updated = client.put(
        f"/users/{user_id}/profile",
        json={"expectedVersion": profile["profileVersion"], "careerSummary": "Updated"},
    ).json()
    assert updated["careerSummary"] == "Updated"
    assert updated["declaredSkills"] == profile["declaredSkills"]
    assert updated["profileVersion"] == profile["profileVersion"] + 1

    unchanged = client.put(
        f"/users/{user_id}/profile",
        json={"expectedVersion": updated["profileVersion"], "careerSummary": "Updated"},
    ).json()
    assert unchanged["profileVersion"] == updated["profileVersion"]
    cleared = client.put(
        f"/users/{user_id}/profile",
        json={"expectedVersion": unchanged["profileVersion"], "careerSummary": ""},
    ).json()
    assert cleared["careerSummary"] == ""
    assert client.get(f"/users/{user_id}/profile").json()["careerSummary"] == ""


@pytest.mark.parametrize("second_format", ["ROADMAP", "STUDY_PLAN"])
def test_new_session_asks_for_format_again(client, second_format):
    create_user(client)
    first_session = create_session(client)
    first = client.post(
        f"/sessions/{first_session}/messages",
        json={
            "message": "start",
            "goalKnown": True,
            "targetDirection": "Backend engineering",
            "supportFormat": "ROADMAP",
        },
    )
    assert first.json()["stage"] == "COMPLETED"

    second_session = create_session(client)
    assert client.get(f"/sessions/{second_session}").json()["supportFormat"] is None
    profile = client.get("/users/user-1/profile").json()
    update = client.put(
        "/users/user-1/profile",
        json={"expectedVersion": profile["profileVersion"], "interests": ["robotics"]},
    )
    assert update.status_code == 200
    second = client.post(
        f"/sessions/{second_session}/messages",
        json={"message": "same direction", "targetDirection": "Backend engineering"},
    )
    assert second.json()["stage"] == "AWAITING_FORMAT"
    assert second.json()["recommendation"] is None

    completed = client.post(
        f"/sessions/{second_session}/support-format",
        json={"supportFormat": second_format},
    ).json()
    assert completed["stage"] == "COMPLETED"
    assert completed["supportFormat"] == second_format
    assert second_format.lower() in completed["recommendation"]["rationale"]


def test_session_keeps_its_format_when_other_session_updates_profile(client):
    create_user(client)
    first_session = create_session(client)
    first = client.post(
        f"/sessions/{first_session}/messages",
        json={
            "message": "start",
            "targetDirection": "Backend engineering",
            "supportFormat": "ROADMAP",
        },
    )
    assert first.json()["stage"] == "COMPLETED"

    second_session = create_session(client)
    second = client.post(
        f"/sessions/{second_session}/messages",
        json={
            "message": "start",
            "targetDirection": "Backend engineering",
            "supportFormat": "STUDY_PLAN",
        },
    )
    assert second.json()["stage"] == "COMPLETED"

    refreshed = client.post(
        f"/sessions/{first_session}/messages", json={"message": ""}
    ).json()
    assert refreshed["stage"] == "COMPLETED"
    assert refreshed["supportFormat"] == "ROADMAP"
    assert "roadmap" in refreshed["recommendation"]["rationale"]


def test_message_can_change_confirmed_direction(client):
    create_user(client)
    session_id = create_session(client)
    first = client.post(
        f"/sessions/{session_id}/messages",
        json={
            "message": "start",
            "goalKnown": True,
            "targetDirection": "Backend engineering",
            "supportFormat": "ROADMAP",
        },
    )
    assert first.status_code == 200
    assert first.json()["stage"] == "COMPLETED"

    changed = client.post(
        f"/sessions/{session_id}/messages",
        json={
            "message": "Actually I prefer data work.",
            "goalKnown": True,
            "targetDirection": "Data engineering",
        },
    )
    assert changed.status_code == 200
    payload = changed.json()
    assert payload["stage"] == "COMPLETED"
    assert payload["selectedDirection"] == "Data engineering"

    profile = client.get("/users/user-1/profile").json()
    assert profile["selectedDirection"]["name"] == "Data engineering"


def test_missing_profile_data_returns_questions_then_resumes(client):
    create_user(
        client,
        declaredSkills=[],
        workExperience={"industry": None, "roles": [], "description": None},
        interests=[],
        motivations=[],
    )
    session_id = create_session(client)

    first = client.post(
        f"/sessions/{session_id}/messages",
        json={"message": "help me explore", "goalKnown": False},
    )
    assert first.status_code == 200
    payload = first.json()
    assert payload["stage"] == "AWAITING_CLARIFICATION"
    assert payload["status"] == "INCOMPLETE"
    assert payload["pendingQuestions"]

    update = client.put(
        "/users/user-1/profile",
        json={
            "expectedVersion": 1,
            "declaredSkills": [{"name": "Python", "level": "advanced"}],
            "interests": ["artificial intelligence"],
        },
    )
    assert update.status_code == 200
    assert update.json()["profileVersion"] == 2

    second = client.post(
        f"/sessions/{session_id}/messages",
        json={"message": "here is my profile", "goalKnown": False},
    )
    assert second.status_code == 200
    assert second.json()["stage"] == "AWAITING_DIRECTION"


def test_profile_version_conflict(client):
    create_user(client)
    response = client.put(
        "/users/user-1/profile",
        json={"expectedVersion": 99, "interests": ["other"]},
    )
    assert response.status_code == 409
    assert response.json()["expectedVersion"] == 99
    assert response.json()["actualVersion"] == 1


def test_not_found_responses(client):
    assert client.get("/users/missing/profile").status_code == 404
    assert client.get("/sessions/missing").status_code == 404


def test_session_creates_missing_profile(client):
    session_id = create_session(client, user_id="new-user")
    assert session_id
    profile = client.get("/users/new-user/profile")
    assert profile.status_code == 200
    assert profile.json()["userId"] == "new-user"
    assert profile.json()["profileVersion"] == 1


def test_direct_worker_endpoints(client):
    interest = client.post(
        "/analyses/interests",
        json={
            "userId": "user-1",
            "sessionId": "session-1",
            "profileVersion": 4,
            "conversationId": "conv-1",
            "interests": ["artificial intelligence"],
            "motivations": ["learning"],
        },
    )
    assert interest.status_code == 200
    assert interest.json()["status"] == "COMPLETED"
    assert interest.json()["profileVersion"] == 4

    competency = client.post(
        "/analyses/competencies",
        json={
            "userId": "user-1",
            "sessionId": "session-1",
            "profileVersion": 4,
            "conversationId": "conv-1",
            "declaredSkills": [{"name": "Python", "level": "advanced"}],
            "targetDirection": "Backend engineering",
            "includeGaps": True,
        },
    )
    assert competency.status_code == 200
    assert competency.json()["status"] == "COMPLETED"

    recommendation = client.post(
        "/recommendations",
        json={
            "userId": "user-1",
            "sessionId": "session-1",
            "profileVersion": 4,
            "conversationId": "conv-1",
            "selectedDirection": "Backend engineering",
            "competencyReport": competency.json(),
            "supportFormat": "MATERIAL_LIST",
        },
    )
    assert recommendation.status_code == 200
    assert recommendation.json()["status"] == "COMPLETED"
    assert recommendation.json()["roadmap"]


def test_persistence_survives_app_restart(tmp_path):
    settings = Settings(
        database_path=tmp_path / "persistent.db",
        llm_provider="fake",
        llm_backoff_seconds=0,
    )
    first_app = create_app(settings)
    with TestClient(first_app) as first_client:
        create_user(first_client)
        session_id = create_session(first_client)

    second_app = create_app(settings)
    with TestClient(second_app) as second_client:
        profile = second_client.get("/users/user-1/profile")
        assert profile.status_code == 200
        assert profile.json()["userId"] == "user-1"
        session = second_client.get(f"/sessions/{session_id}")
        assert session.status_code == 200
        assert session.json()["userId"] == "user-1"
