import sqlite3

import pytest
from fastapi.testclient import TestClient

from skillpath.domain.enums import Status
from skillpath.domain.models import AuditRecord
from skillpath.main import create_app
from tests.conftest import create_session, create_user


def test_delete_session_isolated_and_persistent(settings):
    with TestClient(create_app(settings)) as client:
        create_user(client)
        create_user(client, userId="user-2")
        deleted = create_session(client)
        kept = create_session(client)
        other_user_session = create_session(client, "user-2")
        store = client.app.state.store
        for session_id, user_id in (
            (deleted, "user-1"),
            (kept, "user-1"),
            (other_user_session, "user-2"),
        ):
            store.add_report(
                AuditRecord(
                    user_id=user_id,
                    session_id=session_id,
                    agent="test",
                    status=Status.COMPLETED,
                    profile_version=0,
                )
            )

        response = client.delete(f"/sessions/{deleted}")
        assert response.status_code == 204
        assert response.content == b""
        assert client.get(f"/sessions/{deleted}").status_code == 404
        assert client.get(f"/sessions/{deleted}/reports").status_code == 404
        assert client.delete(f"/sessions/{deleted}").status_code == 404
        assert store.list_reports(deleted) == []
        assert len(store.list_reports(kept)) == 1
        assert len(store.list_reports(other_user_session)) == 1

    with TestClient(create_app(settings)) as client:
        assert client.get(f"/sessions/{deleted}").status_code == 404
        assert client.get(f"/sessions/{kept}").status_code == 200
        assert client.get(f"/sessions/{other_user_session}").status_code == 200
        assert [
            s["sessionId"] for s in client.get("/users/user-1/sessions").json()
        ] == [kept]
        assert client.get("/users/user-1/profile").status_code == 200
        assert client.get("/users/user-2/profile").status_code == 200
        assert client.app.state.store.list_reports(deleted) == []
        assert len(client.app.state.store.list_reports(kept)) == 1
        assert len(client.app.state.store.list_reports(other_user_session)) == 1


def test_delete_unknown_session_returns_not_found(client):
    store = client.app.state.store
    store.add_report(
        AuditRecord(
            user_id="user-1",
            session_id="missing",
            agent="test",
            status=Status.COMPLETED,
            profile_version=0,
        )
    )
    response = client.delete("/sessions/missing")

    assert response.status_code == 404
    assert response.json() == {"detail": "Session missing not found"}
    assert len(store.list_reports("missing")) == 1


def test_delete_session_rolls_back_reports_on_database_error(client, settings):
    create_user(client)
    session_id = create_session(client)
    store = client.app.state.store
    store.add_report(
        AuditRecord(
            user_id="user-1",
            session_id=session_id,
            agent="test",
            status=Status.COMPLETED,
            profile_version=0,
        )
    )
    with sqlite3.connect(settings.database_path) as connection:
        connection.execute(
            """
            CREATE TRIGGER prevent_session_delete BEFORE DELETE ON sessions
            BEGIN
                SELECT RAISE(ABORT, 'delete blocked');
            END
            """
        )

    with pytest.raises(sqlite3.IntegrityError, match="delete blocked"):
        store.delete_session(session_id)

    assert store.get_session(session_id) is not None
    assert len(store.list_reports(session_id)) == 1
