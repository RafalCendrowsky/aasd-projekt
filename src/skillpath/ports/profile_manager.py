from typing import Protocol

from skillpath.domain.models import ProfileUpdateFields, UserProfile
from skillpath.domain.profile_messages import ProfileChanges, ProfileDerivedState


class ProfileManagerPort(Protocol):
    async def create(
        self,
        *,
        user_id: str | None = None,
        initial: ProfileUpdateFields | None = None,
    ) -> UserProfile: ...

    async def load(self, user_id: str) -> UserProfile: ...

    async def update_user_data(
        self,
        user_id: str,
        expected_version: int,
        changes: ProfileChanges,
    ) -> UserProfile: ...

    async def update_derived(
        self,
        user_id: str,
        expected_version: int,
        derived: ProfileDerivedState,
    ) -> UserProfile: ...
