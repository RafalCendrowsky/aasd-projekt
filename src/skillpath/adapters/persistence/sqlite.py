import json
import sqlite3
import threading
from pathlib import Path

from skillpath.domain.base import utc_now
from skillpath.domain.errors import ConflictError, NotFoundError, VersionConflictError
from skillpath.domain.models import AuditRecord, SessionState, UserProfile


class SqliteStore:
    """SQLite implementation of the profile, session and audit repositories."""

    def __init__(self, database_path: str | Path) -> None:
        self._path = str(database_path)
        if self._path != ":memory:":
            Path(self._path).expanduser().resolve().parent.mkdir(
                parents=True, exist_ok=True
            )
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA busy_timeout = 5000")
        self._create_schema()

    def _create_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS profiles (
                    user_id TEXT PRIMARY KEY,
                    profile_version INTEGER NOT NULL,
                    document TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    profile_version INTEGER NOT NULL,
                    state TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES profiles(user_id)
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_user
                    ON sessions(user_id);

                CREATE INDEX IF NOT EXISTS idx_sessions_user_created
                    ON sessions(user_id, created_at);

                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    session_id TEXT,
                    agent TEXT NOT NULL,
                    status TEXT NOT NULL,
                    profile_version INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_reports_session
                    ON reports(session_id);
                """
            )
            columns = {
                row["name"] for row in self._conn.execute("PRAGMA table_info(reports)")
            }
            if "conversation_id" in columns:
                self._conn.execute(
                    """CREATE TABLE reports_without_conversation_id (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id TEXT NOT NULL,
                        session_id TEXT,
                        agent TEXT NOT NULL,
                        status TEXT NOT NULL,
                        profile_version INTEGER NOT NULL,
                        payload TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    )"""
                )
                self._conn.execute(
                    """INSERT INTO reports_without_conversation_id
                        (id, user_id, session_id, agent, status, profile_version,
                         payload, created_at)
                        SELECT id, user_id, session_id, agent, status, profile_version,
                               payload, created_at FROM reports"""
                )
                self._conn.execute("DROP TABLE reports")
                self._conn.execute(
                    "ALTER TABLE reports_without_conversation_id RENAME TO reports"
                )
                self._conn.execute(
                    "CREATE INDEX idx_reports_session ON reports(session_id)"
                )

    # Profiles -----------------------------------------------------------------
    def create_profile(self, profile: UserProfile) -> UserProfile:
        document = profile.model_dump(mode="json", by_alias=False)
        with self._lock, self._conn:
            try:
                self._conn.execute(
                    """
                    INSERT INTO profiles
                        (user_id, profile_version, document, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        profile.user_id,
                        profile.profile_version,
                        json.dumps(document),
                        profile.created_at.isoformat(),
                        profile.updated_at.isoformat(),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ConflictError(
                    f"Profile {profile.user_id} already exists"
                ) from exc
        return profile

    def get_profile(self, user_id: str) -> UserProfile | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT document FROM profiles WHERE user_id = ?", (user_id,)
            ).fetchone()
        if row is None:
            return None
        return UserProfile.model_validate(json.loads(row["document"]))

    def save_profile(
        self,
        profile: UserProfile,
        expected_version: int,
        *,
        bump: bool = True,
    ) -> UserProfile:
        with self._lock, self._conn:
            row = self._conn.execute(
                "SELECT profile_version FROM profiles WHERE user_id = ?",
                (profile.user_id,),
            ).fetchone()
            if row is None:
                raise NotFoundError(f"Profile {profile.user_id} not found")
            actual = int(row["profile_version"])
            if actual != expected_version:
                raise VersionConflictError(profile.user_id, expected_version, actual)
            new_version = actual + 1 if bump else actual
            updated = profile.model_copy(
                update={
                    "profile_version": new_version,
                    "updated_at": utc_now(),
                }
            )
            document = updated.model_dump(mode="json", by_alias=False)
            cursor = self._conn.execute(
                """
                UPDATE profiles
                   SET profile_version = ?, document = ?, updated_at = ?
                 WHERE user_id = ? AND profile_version = ?
                """,
                (
                    new_version,
                    json.dumps(document),
                    updated.updated_at.isoformat(),
                    updated.user_id,
                    actual,
                ),
            )
            if cursor.rowcount != 1:
                raise VersionConflictError(profile.user_id, expected_version, actual)
        return updated

    # Sessions -----------------------------------------------------------------
    def create_session(self, session: SessionState) -> SessionState:
        document = session.model_dump(mode="json", by_alias=False)
        with self._lock, self._conn:
            try:
                self._conn.execute(
                    """
                    INSERT INTO sessions
                        (session_id, user_id, stage, profile_version, state,
                         created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session.session_id,
                        session.user_id,
                        session.stage.value,
                        session.profile_version,
                        json.dumps(document),
                        session.created_at.isoformat(),
                        session.updated_at.isoformat(),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                if "foreign key" in str(exc).lower():
                    raise NotFoundError(f"Profile {session.user_id} not found") from exc
                raise ConflictError(
                    f"Session {session.session_id} already exists"
                ) from exc
        return session

    def get_session(self, session_id: str) -> SessionState | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT state FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if row is None:
            return None
        return SessionState.model_validate(json.loads(row["state"]))

    def list_sessions(self, user_id: str) -> list[SessionState]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT state FROM sessions
                 WHERE user_id = ?
                 ORDER BY created_at, rowid
                """,
                (user_id,),
            ).fetchall()
        return [SessionState.model_validate(json.loads(row["state"])) for row in rows]

    def save_session(self, session: SessionState) -> SessionState:
        updated = session.model_copy(update={"updated_at": utc_now()})
        document = updated.model_dump(mode="json", by_alias=False)
        with self._lock, self._conn:
            cursor = self._conn.execute(
                """
                UPDATE sessions
                   SET stage = ?, profile_version = ?, state = ?, updated_at = ?
                 WHERE session_id = ?
                """,
                (
                    updated.stage.value,
                    updated.profile_version,
                    json.dumps(document),
                    updated.updated_at.isoformat(),
                    updated.session_id,
                ),
            )
            if cursor.rowcount != 1:
                raise NotFoundError(f"Session {updated.session_id} not found")
        return updated

    def delete_session(self, session_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM reports WHERE session_id = ?", (session_id,)
            )
            cursor = self._conn.execute(
                "DELETE FROM sessions WHERE session_id = ?", (session_id,)
            )
            if cursor.rowcount != 1:
                raise NotFoundError(f"Session {session_id} not found")

    # Reports ------------------------------------------------------------------
    def add_report(self, record: AuditRecord) -> None:
        payload = record.model_dump(mode="json", by_alias=False)
        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO reports
                    (user_id, session_id, agent, status,
                     profile_version, payload, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.user_id,
                    record.session_id,
                    record.agent,
                    record.status.value,
                    record.profile_version,
                    json.dumps(payload),
                    record.created_at.isoformat(),
                ),
            )

    def list_reports(self, session_id: str) -> list[AuditRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload FROM reports WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()
        return [AuditRecord.model_validate(json.loads(row["payload"])) for row in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
