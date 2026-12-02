from typing import Protocol

from skillpath.domain.profile_messages import (
    CreateProfileRequest,
    LoadProfileRequest,
    ProfileSnapshot,
    ProfileWriteRequest,
    ProfileWriteResult,
)


class ProfileManagerPort(Protocol):
    async def create_profile(
        self, request: CreateProfileRequest
    ) -> ProfileSnapshot: ...

    async def load_profile(self, request: LoadProfileRequest) -> ProfileSnapshot: ...

    async def write_profile(
        self, request: ProfileWriteRequest
    ) -> ProfileWriteResult: ...
