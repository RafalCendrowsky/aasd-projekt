from dataclasses import dataclass

from skillpath.domain.enums import SupportFormat
from skillpath.domain.models import ProfileUpdateFields


@dataclass
class MessageCommand:
    message: str = ""
    goal_known: bool | None = None
    target_direction: str | None = None
    selected_direction: str | None = None
    support_format: SupportFormat | None = None
    profile_updates: ProfileUpdateFields | None = None
