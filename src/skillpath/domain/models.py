from datetime import datetime
from typing import TYPE_CHECKING, Any

from pydantic import Field

from .base import ApiModel, utc_now
from .enums import (
    DirectionStatus,
    EvidenceLevel,
    Status,
    SupportFormat,
    WorkflowStage,
)

if TYPE_CHECKING:
    from .profile_messages import ProfileChanges


MAX_CONVERSATION_TURNS = 100


class Skill(ApiModel):
    name: str
    level: str | None = None
    evidence: EvidenceLevel = EvidenceLevel.SELF_DECLARED
    note: str | None = None


class WorkExperience(ApiModel):
    industry: str | None = None
    roles: list[str] = Field(default_factory=list)
    description: str | None = None


class CandidateDirection(ApiModel):
    name: str
    explanation: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class SkillAssessment(ApiModel):
    name: str
    level: str | None = None
    evidence: EvidenceLevel = EvidenceLevel.SELF_DECLARED
    transferable_to: list[str] = Field(default_factory=list)


class SkillGap(ApiModel):
    skill: str
    required_level: str | None = None
    current_level: str | None = None
    recommended_action: str | None = None


class LearningSource(ApiModel):
    title: str
    url: str | None = None
    verified: bool = False


class RoadmapStep(ApiModel):
    order: int
    title: str
    description: str
    skills: list[str] = Field(default_factory=list)
    estimated_effort: str | None = None


class SelectedDirection(ApiModel):
    name: str
    status: DirectionStatus = DirectionStatus.PROPOSED
    rationale: str | None = None
    confirmed_at: datetime | None = None


class InterestReport(ApiModel):
    status: Status = Status.COMPLETED
    candidate_directions: list[CandidateDirection] = Field(default_factory=list)
    explanations: list[str] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    profile_version: int = 0
    conversation_id: str | None = None
    reason: str | None = None


class CompetencyReport(ApiModel):
    status: Status = Status.COMPLETED
    declared_skills: list[SkillAssessment] = Field(default_factory=list)
    transferable_skills: list[SkillAssessment] = Field(default_factory=list)
    potential_gaps: list[SkillGap] = Field(default_factory=list)
    evidence_level: EvidenceLevel = EvidenceLevel.SELF_DECLARED
    missing_fields: list[str] = Field(default_factory=list)
    profile_version: int = 0
    conversation_id: str | None = None
    reason: str | None = None


class RecommendationResult(ApiModel):
    status: Status = Status.COMPLETED
    roadmap: list[RoadmapStep] = Field(default_factory=list)
    rationale: str = ""
    missing_fields: list[str] = Field(default_factory=list)
    profile_version: int = 0
    conversation_id: str | None = None
    sources: list[LearningSource] = Field(default_factory=list)
    reason: str | None = None


class ProfileReports(ApiModel):
    interest: InterestReport | None = None
    competency: CompetencyReport | None = None
    recommendation: RecommendationResult | None = None


class UserProfile(ApiModel):
    user_id: str
    profile_version: int = 1
    career_summary: str | None = None
    work_experience: WorkExperience = Field(default_factory=WorkExperience)
    declared_skills: list[Skill] = Field(default_factory=list)
    transferable_skills: list[Skill] = Field(default_factory=list)
    interests: list[str] = Field(default_factory=list)
    motivations: list[str] = Field(default_factory=list)
    preferred_tasks: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    preferred_environment: str | None = None
    target_competencies: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    selected_direction: SelectedDirection | None = None
    potential_gaps: list[SkillGap] = Field(default_factory=list)
    support_format: SupportFormat | None = None
    reports: ProfileReports = Field(default_factory=ProfileReports)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ProfileUpdateFields(ApiModel):
    career_summary: str | None = None
    work_experience: WorkExperience | None = None
    declared_skills: list[Skill] | None = None
    transferable_skills: list[Skill] | None = None
    interests: list[str] | None = None
    motivations: list[str] | None = None
    preferred_tasks: list[str] | None = None
    constraints: list[str] | None = None
    preferred_environment: str | None = None
    target_competencies: list[str] | None = None
    notes: list[str] | None = None

    def is_empty(self) -> bool:
        return all(
            getattr(self, name) is None
            for name in (
                "career_summary",
                "work_experience",
                "declared_skills",
                "transferable_skills",
                "interests",
                "motivations",
                "preferred_tasks",
                "constraints",
                "preferred_environment",
                "target_competencies",
                "notes",
            )
        )


class IntakeExtraction(ApiModel):
    goal_known: bool | None = None
    target_direction: str | None = None
    selected_direction: str | None = None
    support_format: SupportFormat | None = None
    profile_updates: ProfileUpdateFields = Field(default_factory=ProfileUpdateFields)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)

    def apply_to(
        self,
        session: "SessionState",
        changes: "ProfileChanges",
    ) -> None:
        if self.goal_known is not None and not session.selected_direction:
            session.goal_known = self.goal_known
            if self.goal_known is False:
                session.target_direction = None
                session.selected_direction = None
                changes.clear_selected_direction = True
        if self.target_direction:
            direction = self.target_direction.strip()
            if direction:
                session.target_direction = direction
                session.selected_direction = direction
                session.goal_known = True
                changes.selected_direction = direction
        if self.selected_direction:
            direction = self.selected_direction.strip()
            if direction:
                session.target_direction = direction
                session.selected_direction = direction
                session.goal_known = True
                changes.selected_direction = direction
        if self.support_format is not None:
            session.support_format = self.support_format
            changes.support_format = self.support_format
        if not self.profile_updates.is_empty():
            changes.updates = self.profile_updates


class Turn(ApiModel):
    role: str
    content: str
    created_at: datetime = Field(default_factory=utc_now)


class SessionState(ApiModel):
    session_id: str
    user_id: str
    stage: WorkflowStage = WorkflowStage.INTAKE
    profile_version: int = 1
    goal_known: bool | None = None
    target_direction: str | None = None
    selected_direction: str | None = None
    gap_analysis_direction: str | None = None
    support_format: SupportFormat | None = None
    interest_report: InterestReport | None = None
    competency_report: CompetencyReport | None = None
    recommendation: RecommendationResult | None = None
    pending_questions: list[str] = Field(default_factory=list)
    conversation: list[Turn] = Field(default_factory=list)
    last_error: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def reset_derived(self) -> None:
        self.interest_report = None
        self.competency_report = None
        self.recommendation = None
        self.gap_analysis_direction = None
        self.pending_questions = []
        self.last_error = None
        self.stage = WorkflowStage.INTAKE

    def append_turn(self, role: str, content: str) -> None:
        self.conversation.append(Turn(role=role, content=content))
        if len(self.conversation) > MAX_CONVERSATION_TURNS:
            self.conversation = self.conversation[-MAX_CONVERSATION_TURNS:]

    def mark_failed(self, reason: str) -> None:
        self.stage = WorkflowStage.FAILED
        self.last_error = reason
        self.pending_questions = []


class InterestContext(ApiModel):
    user_id: str
    session_id: str
    profile_version: int
    conversation_id: str
    career_summary: str | None = None
    interests: list[str] = Field(default_factory=list)
    motivations: list[str] = Field(default_factory=list)
    preferred_tasks: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    preferred_environment: str | None = None
    target_direction: str | None = None


class CompetencyContext(ApiModel):
    user_id: str
    session_id: str
    profile_version: int
    conversation_id: str
    career_summary: str | None = None
    work_experience: WorkExperience = Field(default_factory=WorkExperience)
    declared_skills: list[Skill] = Field(default_factory=list)
    target_competencies: list[str] = Field(default_factory=list)
    target_direction: str | None = None
    include_gaps: bool = False


class RecommendationContext(ApiModel):
    user_id: str
    session_id: str
    profile_version: int
    conversation_id: str
    career_summary: str | None = None
    selected_direction: str
    competency_report: CompetencyReport
    interest_report: InterestReport | None = None
    support_format: SupportFormat = SupportFormat.ROADMAP
    interests: list[str] = Field(default_factory=list)
    motivations: list[str] = Field(default_factory=list)
    preferred_tasks: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)


class TurnResult(ApiModel):
    session_id: str
    conversation_id: str
    stage: WorkflowStage
    status: Status
    reply: str
    profile_version: int
    pending_questions: list[str] = Field(default_factory=list)
    candidate_directions: list[CandidateDirection] = Field(default_factory=list)
    interest_report: InterestReport | None = None
    competency_report: CompetencyReport | None = None
    recommendation: RecommendationResult | None = None
    selected_direction: str | None = None
    support_format: SupportFormat | None = None
    last_error: str | None = None

    @classmethod
    def from_session(
        cls,
        session: SessionState,
        reply: str,
        conversation_id: str,
    ) -> "TurnResult":
        if session.stage == WorkflowStage.FAILED:
            status = Status.FAILED
        elif session.stage == WorkflowStage.AWAITING_CLARIFICATION:
            status = Status.INCOMPLETE
        else:
            status = Status.COMPLETED
        candidates = (
            list(session.interest_report.candidate_directions)
            if session.interest_report
            else []
        )
        return cls(
            session_id=session.session_id,
            conversation_id=conversation_id,
            stage=session.stage,
            status=status,
            reply=reply,
            profile_version=session.profile_version,
            pending_questions=session.pending_questions,
            candidate_directions=candidates,
            interest_report=session.interest_report,
            competency_report=session.competency_report,
            recommendation=session.recommendation,
            selected_direction=session.selected_direction,
            support_format=session.support_format,
            last_error=session.last_error,
        )


class AuditRecord(ApiModel):
    conversation_id: str
    user_id: str
    session_id: str | None = None
    agent: str
    status: Status
    profile_version: int
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)

    @classmethod
    def from_report(
        cls,
        *,
        session: "SessionState",
        conversation_id: str,
        agent: str,
        status: Status,
        profile_version: int,
        report: Any,
    ) -> "AuditRecord":
        return cls(
            conversation_id=conversation_id,
            user_id=session.user_id,
            session_id=session.session_id,
            agent=agent,
            status=status,
            profile_version=profile_version,
            payload=report.model_dump(mode="json", by_alias=True),
        )
