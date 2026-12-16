import pytest
from fastapi.testclient import TestClient

from skillpath.config import Settings
from skillpath.main import create_app
from tests.conftest import create_session, create_user

BACKEND_GOAL = "I have advanced Java skills and want to become a Backend engineer."


def finish_check(client, response):
    assert response.status_code == 200
    assert response.json()["stage"] == "AWAITING_COMPETENCY_CHECK"
    session_id = response.json()["sessionId"]
    result = client.post(f"/sessions/{session_id}/message", json={"message": "skip"})
    assert result.status_code == 200
    return result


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
    assert user["declaredSkills"] == []
    session_id = create_session(client)

    message = client.post(
        f"/sessions/{session_id}/message",
        json={
            "message": (
                "I have advanced Python and intermediate SQL skills, enjoy data work, "
                "and want to explore options."
            )
        },
    )
    assert message.status_code == 200
    payload = message.json()
    assert payload["stage"] == "AWAITING_DIRECTION"
    assert payload["status"] == "COMPLETED"
    assert len(payload["candidateDirections"]) >= 2
    direction = payload["candidateDirections"][0]["name"]

    completed = client.post(
        f"/sessions/{session_id}/message",
        json={"message": f"I choose {direction} and want a roadmap."},
    )
    assert completed.status_code == 200
    completed = finish_check(client, completed)
    result = completed.json()
    assert result["stage"] == "COMPLETED"
    assert result["recommendation"]["status"] == "COMPLETED"
    assert len(result["recommendation"]["roadmap"]) >= 3
    assert direction in result["reply"]

    profile = client.get("/users/user-1/profile").json()
    assert profile["profileVersion"] >= 2
    assert {skill["name"] for skill in profile["declaredSkills"]} == {
        "Python",
        "SQL",
    }
    assert profile["interests"] == ["data work"]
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


def test_known_target_flow_completes_after_optional_check(client):
    create_user(client)
    session_id = create_session(client)
    response = client.post(
        f"/sessions/{session_id}/message",
        json={
            "message": (
                "I have advanced Python skills and want to focus on Backend "
                "engineering. "
                "I'd like a study plan."
            )
        },
    )
    assert response.status_code == 200
    payload = finish_check(client, response).json()
    assert payload["stage"] == "COMPLETED"
    assert payload["interestReport"] is None
    assert payload["recommendation"]["status"] == "COMPLETED"
    assert payload["selectedDirection"] == "Backend engineering"
    assert payload["supportFormat"] == "STUDY_PLAN"


def test_learning_preference_selects_support_format(client):
    create_user(client)
    session_id = create_session(client)

    initial = client.post(
        f"/sessions/{session_id}/message",
        json={"message": BACKEND_GOAL},
    )
    assert initial.status_code == 200
    initial = finish_check(client, initial)
    assert initial.json()["stage"] == "AWAITING_FORMAT"
    assert "how do you prefer to learn" in initial.json()["reply"].lower()
    assert not any(
        value in initial.json()["reply"]
        for value in (
            "ROADMAP",
            "STUDY_PLAN",
            "MATERIAL_LIST",
            "COURSE_RECOMMENDATION",
        )
    )

    answer = client.post(
        f"/sessions/{session_id}/message",
        json={
            "message": "I learn best by building projects and trying things hands-on."
        },
    )

    assert answer.status_code == 200
    payload = answer.json()
    assert payload["stage"] == "COMPLETED"
    assert payload["supportFormat"] == "ROADMAP"
    assert payload["recommendation"]["status"] == "COMPLETED"
    assert client.get("/users/user-1/profile").json()["supportFormat"] == "ROADMAP"


def test_conflicting_learning_preferences_get_followup_then_resolve(client):
    create_user(client)
    session_id = create_session(client)

    initial = client.post(
        f"/sessions/{session_id}/message",
        json={"message": BACKEND_GOAL},
    )
    assert initial.status_code == 200
    initial = finish_check(client, initial)
    assert initial.json()["stage"] == "AWAITING_FORMAT"

    ambiguous = client.post(
        f"/sessions/{session_id}/message",
        json={
            "message": (
                "Guided lessons help me, but I also work well with self-paced "
                "resources."
            )
        },
    )
    assert ambiguous.status_code == 200
    pending = ambiguous.json()
    assert pending["stage"] == "AWAITING_FORMAT"
    assert pending["supportFormat"] is None
    assert "describe a learning experience" in pending["reply"].lower()
    assert "COURSE_RECOMMENDATION" not in pending["reply"]

    resolved = client.post(
        f"/sessions/{session_id}/message",
        json={"message": "I prefer reading documentation at my own pace."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["stage"] == "COMPLETED"
    assert resolved.json()["supportFormat"] == "MATERIAL_LIST"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("I learn best with a structured weekly schedule.", "STUDY_PLAN"),
        ("I prefer guided lessons with an instructor.", "COURSE_RECOMMENDATION"),
        ("I prefer reading documentation independently.", "MATERIAL_LIST"),
        ("I learn by doing hands-on projects.", "ROADMAP"),
    ],
)
def test_learning_styles_select_appropriate_format(client, message, expected):
    create_user(client)
    session_id = create_session(client)
    response = client.post(
        f"/sessions/{session_id}/message",
        json={"message": BACKEND_GOAL},
    )
    response = finish_check(client, response)
    assert response.json()["stage"] == "AWAITING_FORMAT"

    response = client.post(f"/sessions/{session_id}/message", json={"message": message})

    assert response.status_code == 200
    assert response.json()["stage"] == "COMPLETED"
    assert response.json()["supportFormat"] == expected
    assert response.json()["selectedDirection"] == "Backend engineer"


def test_uncertain_learning_preference_preserves_direction_and_asks_again(client):
    create_user(client)
    session_id = create_session(client)
    first = client.post(
        f"/sessions/{session_id}/message",
        json={"message": BACKEND_GOAL},
    )
    first = finish_check(client, first)
    assert first.json()["stage"] == "AWAITING_FORMAT"

    uncertain = client.post(
        f"/sessions/{session_id}/message",
        json={"message": "I'm not sure; I don't like guided lessons."},
    )
    assert uncertain.status_code == 200
    assert uncertain.json()["stage"] == "AWAITING_FORMAT"
    assert uncertain.json()["supportFormat"] is None
    assert uncertain.json()["selectedDirection"] == "Backend engineer"
    assert "describe a learning experience" in uncertain.json()["reply"].lower()

    still_uncertain = client.post(
        f"/sessions/{session_id}/message", json={"message": "I'm not sure."}
    )
    assert still_uncertain.json()["stage"] == "AWAITING_FORMAT"
    assert "which would help you most" in still_uncertain.json()["reply"].lower()


def test_format_followup_survives_profile_updates(client):
    create_user(client)
    session_id = create_session(client)
    first = client.post(
        f"/sessions/{session_id}/message",
        json={"message": BACKEND_GOAL},
    )
    first = finish_check(client, first)
    assert first.json()["stage"] == "AWAITING_FORMAT"

    followup = client.post(
        f"/sessions/{session_id}/message",
        json={"message": "I have intermediate Python skills; I'm not sure yet."},
    )
    followup = finish_check(client, followup)
    assert followup.json()["stage"] == "AWAITING_FORMAT"
    assert "describe a learning experience" in followup.json()["reply"].lower()
    assert "Python" in {
        skill["name"]
        for skill in client.get("/users/user-1/profile").json()["declaredSkills"]
    }


def test_message_can_change_confirmed_direction(client):
    create_user(client)
    session_id = create_session(client)
    first = client.post(
        f"/sessions/{session_id}/message",
        json={
            "message": (
                "I have advanced Python skills and want to focus on Backend "
                "engineering "
                "with a roadmap."
            )
        },
    )
    assert first.status_code == 200
    first = finish_check(client, first)
    assert first.json()["stage"] == "COMPLETED"

    changed = client.post(
        f"/sessions/{session_id}/message",
        json={"message": "I prefer Data engineering and want a course recommendation."},
    )
    assert changed.status_code == 200
    changed = finish_check(client, changed)
    payload = changed.json()
    assert payload["stage"] == "COMPLETED"
    assert payload["selectedDirection"] == "Data engineering"

    profile = client.get("/users/user-1/profile").json()
    assert profile["selectedDirection"]["name"] == "Data engineering"


def test_missing_profile_data_returns_questions_then_resumes(client):
    create_user(client)
    session_id = create_session(client)

    first = client.post(
        f"/sessions/{session_id}/message",
        json={"message": "I want to explore options."},
    )
    assert first.status_code == 200
    payload = first.json()
    assert payload["stage"] == "AWAITING_CLARIFICATION"
    assert payload["status"] == "INCOMPLETE"
    assert payload["pendingQuestions"]

    second = client.post(
        f"/sessions/{session_id}/message",
        json={"message": "I have advanced Python skills and enjoy machine learning."},
    )
    assert second.status_code == 200
    assert second.json()["stage"] == "AWAITING_DIRECTION"


def test_public_requests_reject_structured_profile_and_workflow_fields(client):
    created = client.post(
        "/users",
        json={"userId": "user-1", "interests": ["data"], "declaredSkills": []},
    )
    assert created.status_code == 422

    create_user(client)
    session_id = create_session(client)
    response = client.post(
        f"/sessions/{session_id}/message",
        json={
            "message": "I want to explore options.",
            "goalKnown": False,
            "supportFormat": "ROADMAP",
            "targetDirection": "Backend engineering",
            "profileUpdates": {"interests": ["data"]},
        },
    )
    assert response.status_code == 422


def test_legacy_mutation_and_messages_routes_are_not_exposed(client):
    create_user(client)
    session_id = create_session(client)

    assert client.put("/users/user-1/profile", json={}).status_code == 405
    assert (
        client.post(
            f"/sessions/{session_id}/messages", json={"message": "Hi"}
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/sessions/{session_id}/direction",
            json={"direction": "Backend engineering"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/sessions/{session_id}/support-format",
            json={"supportFormat": "ROADMAP"},
        ).status_code
        == 404
    )


def test_not_found_responses(client):
    assert client.get("/users/missing/profile").status_code == 404
    assert client.get("/sessions/missing").status_code == 404


def test_list_user_sessions_returns_empty_list(client):
    create_user(client)

    response = client.get("/users/user-1/sessions")

    assert response.status_code == 200
    assert response.json() == []


def test_list_user_sessions_returns_current_states_in_creation_order(client):
    create_user(client)
    first_session_id = create_session(client)
    other_user_session_id = create_session(client, user_id="user-2")
    second_session_id = create_session(client)
    updated = client.post(
        f"/sessions/{first_session_id}/message",
        json={"message": "I have advanced Python skills and enjoy machine learning."},
    )
    assert updated.status_code == 200

    response = client.get("/users/user-1/sessions")

    assert response.status_code == 200
    sessions = response.json()
    assert [session["sessionId"] for session in sessions] == [
        first_session_id,
        second_session_id,
    ]
    assert sessions[0]["stage"] == updated.json()["stage"]
    assert sessions[0] == client.get(f"/sessions/{first_session_id}").json()
    assert other_user_session_id not in {session["sessionId"] for session in sessions}


def test_list_sessions_for_unknown_user_does_not_create_profile(client):
    response = client.get("/users/missing/sessions")

    assert response.status_code == 404
    assert client.get("/users/missing/profile").status_code == 404


def test_text_can_restart_discovery_after_completed_session(client):
    create_user(client)
    session_id = create_session(client)
    completed = client.post(
        f"/sessions/{session_id}/message",
        json={
            "message": (
                "I have advanced Python skills and want to focus on Backend "
                "engineering with a roadmap."
            )
        },
    )
    completed = finish_check(client, completed)
    assert completed.json()["stage"] == "COMPLETED"

    discovery = client.post(
        f"/sessions/{session_id}/message",
        json={"message": "I want to explore other directions instead."},
    )

    assert discovery.status_code == 200
    assert discovery.json()["stage"] == "AWAITING_DIRECTION"
    assert discovery.json()["selectedDirection"] is None
    assert client.get("/users/user-1/profile").json()["selectedDirection"] is None


def test_text_can_select_candidate_by_order(client):
    create_user(client)
    session_id = create_session(client)
    discovery = client.post(
        f"/sessions/{session_id}/message",
        json={"message": "I have advanced Python skills and want to explore options."},
    )
    candidates = discovery.json()["candidateDirections"]
    assert len(candidates) >= 2

    selected = client.post(
        f"/sessions/{session_id}/message",
        json={"message": "I choose the second one and would like a roadmap."},
    )

    assert selected.status_code == 200
    selected = finish_check(client, selected)
    assert selected.json()["selectedDirection"] == candidates[1]["name"]
    assert selected.json()["stage"] == "COMPLETED"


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
        sessions = second_client.get("/users/user-1/sessions")
        assert sessions.status_code == 200
        assert sessions.json() == [session.json()]
