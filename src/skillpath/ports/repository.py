from typing import Protocol

from skillpath.domain.models import AuditRecord, SessionState, UserProfile


class ProfileRepository(Protocol):
    def create_profile(self, profile: UserProfile) -> UserProfile: ...

    def get_profile(self, user_id: str) -> UserProfile | None: ...

    def save_profile(
        self,
        profile: UserProfile,
        expected_version: int,
        *,
        bump: bool = True,
    ) -> UserProfile: ...


class SessionRepository(Protocol):
    def create_session(self, session: SessionState) -> SessionState: ...

    def get_session(self, session_id: str) -> SessionState | None: ...

    def list_sessions(self, user_id: str) -> list[SessionState]: ...

    def save_session(self, session: SessionState) -> SessionState: ...

    def delete_session(self, session_id: str) -> None: ...


class ReportRepository(Protocol):
    def add_report(self, record: AuditRecord) -> None: ...

    def list_reports(self, session_id: str) -> list[AuditRecord]: ...
