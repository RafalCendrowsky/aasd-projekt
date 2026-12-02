from dataclasses import dataclass

from skillpath.domain.enums import SupportFormat
from skillpath.domain.models import ProfileUpdateFields, SessionState
from skillpath.domain.profile_messages import ProfileChanges


@dataclass
class MessageCommand:
    message: str = ""
    goal_known: bool | None = None
    target_direction: str | None = None
    selected_direction: str | None = None
    support_format: SupportFormat | None = None
    profile_updates: ProfileUpdateFields | None = None

    def apply_to(self, session: SessionState) -> ProfileChanges:
        changes = ProfileChanges()
        if self.goal_known is not None:
            session.goal_known = self.goal_known
            if self.goal_known is False:
                session.target_direction = None
                session.selected_direction = None
                changes.clear_selected_direction = True
        if self.target_direction:
            direction = self.target_direction.strip()
            session.target_direction = direction
            session.selected_direction = direction
            session.goal_known = True
            changes.selected_direction = direction
        if self.profile_updates and not self.profile_updates.is_empty():
            changes.updates = self.profile_updates
        if self.selected_direction:
            direction = self.selected_direction.strip()
            session.target_direction = direction
            session.selected_direction = direction
            session.goal_known = True
            changes.selected_direction = direction
        if self.support_format is not None:
            session.support_format = self.support_format
            changes.support_format = self.support_format
        return changes
