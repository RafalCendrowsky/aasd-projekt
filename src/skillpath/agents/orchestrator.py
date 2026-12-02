import asyncio
import logging
import uuid
from typing import Any

from skillpath.domain.base import utc_now
from skillpath.domain.commands import MessageCommand
from skillpath.domain.enums import (
    DirectionStatus,
    ProfileWriteMode,
    ProfileWriteOutcome,
    Status,
    SupportFormat,
    WorkflowStage,
)
from skillpath.domain.errors import (
    LLMError,
    NotFoundError,
    VersionConflictError,
)
from skillpath.domain.models import (
    AuditRecord,
    CandidateDirection,
    CompetencyContext,
    IntakeExtraction,
    InterestContext,
    ProfileUpdateFields,
    RecommendationContext,
    SessionState,
    Turn,
    TurnResult,
    UserProfile,
)
from skillpath.domain.profile_messages import (
    CreateProfileRequest,
    LoadProfileRequest,
    ProfileChanges,
    ProfileDerivedState,
    ProfileWriteRequest,
    ProfileWriteResult,
)
from skillpath.ports.llm import LLMPort
from skillpath.ports.profile_manager import ProfileManagerPort
from skillpath.ports.repository import ReportRepository, SessionRepository

from .competency import CompetencyAgent
from .generation import generate_model
from .interest import InterestAgent
from .prompts import load_prompt
from .recommendation import RecommendationAgent

logger = logging.getLogger(__name__)

MAX_CONVERSATION_TURNS = 100
INTAKE_CONFIDENCE_THRESHOLD = 0.5

FIELD_QUESTIONS = {
    "declaredSkills": (
        "Which skills, tools or technologies have you used professionally, and at "
        "what level?"
    ),
    "workExperience": (
        "Please describe your professional experience: industry, roles and main "
        "responsibilities."
    ),
    "interests": "Which topics, activities or problems do you find most engaging?",
    "preferredTasks": "Which kinds of tasks would you like to do more of?",
    "motivations": "What motivates you in your career?",
    "targetDirection": "Which development direction would you like to pursue?",
    "targetCompetencies": (
        "Which competencies does the target direction require? If you are not sure, "
        "leave this to the competency analysis."
    ),
    "additionalProfileData": (
        "Please provide any additional profile information that would help the "
        "analysis."
    ),
    "roadmap": "The plan needs more profile or preference information.",
}

GOAL_QUESTION = (
    "Do you already know which development direction you want to pursue, or should I "
    "help you find possible directions?"
)
DIRECTION_QUESTION = "Which development direction would you like to pursue?"
FORMAT_QUESTION = (
    "Which form of support would you like? Choose one of: ROADMAP, STUDY_PLAN, "
    "MATERIAL_LIST, COURSE_RECOMMENDATION."
)


class OrchestratorAgent:
    def __init__(
        self,
        profile_manager: ProfileManagerPort,
        sessions: SessionRepository,
        reports: ReportRepository,
        interest_agent: InterestAgent,
        competency_agent: CompetencyAgent,
        recommendation_agent: RecommendationAgent,
        llm: LLMPort,
    ) -> None:
        self.profile_manager = profile_manager
        self.sessions = sessions
        self.reports = reports
        self.interest_agent = interest_agent
        self.competency_agent = competency_agent
        self.recommendation_agent = recommendation_agent
        self.llm = llm
        self.intake_system_prompt = load_prompt("intake.txt")

    # Public operations --------------------------------------------------------
    async def create_user(
        self,
        *,
        user_id: str | None = None,
        initial: ProfileUpdateFields | None = None,
    ) -> UserProfile:
        snapshot = await self.profile_manager.create_profile(
            CreateProfileRequest(user_id=user_id, initial=initial)
        )
        return snapshot.profile

    async def get_profile(self, user_id: str) -> UserProfile:
        snapshot = await self.profile_manager.load_profile(
            LoadProfileRequest(user_id=user_id)
        )
        return snapshot.profile

    async def update_profile(
        self,
        user_id: str,
        updates: ProfileUpdateFields,
        expected_version: int,
    ) -> UserProfile:
        result = await self.profile_manager.write_profile(
            ProfileWriteRequest(
                user_id=user_id,
                expected_version=expected_version,
                mode=ProfileWriteMode.USER_DATA,
                changes=ProfileChanges(updates=updates),
            )
        )
        if result.status == ProfileWriteOutcome.REJECTED:
            self._raise_write_error(result, expected_version)
        return result.profile or await self.get_profile(user_id)

    async def create_session(self, user_id: str) -> SessionState:
        profile = await self.get_profile(user_id)
        now = utc_now()
        session = SessionState(
            session_id=f"session-{uuid.uuid4().hex[:12]}",
            user_id=user_id,
            profile_version=profile.profile_version,
            goal_known=True if profile.selected_direction else None,
            target_direction=(
                profile.selected_direction.name if profile.selected_direction else None
            ),
            selected_direction=(
                profile.selected_direction.name if profile.selected_direction else None
            ),
            support_format=profile.support_format,
            created_at=now,
            updated_at=now,
        )
        return self.sessions.create_session(session)

    def get_session(self, session_id: str) -> SessionState:
        session = self.sessions.get_session(session_id)
        if session is None:
            raise NotFoundError(f"Session {session_id} not found")
        return session

    async def handle_message(
        self, session_id: str, command: MessageCommand
    ) -> TurnResult:
        session, profile = await self._load(session_id)
        conversation_id = self._conversation_id()
        if session.stage == WorkflowStage.FAILED:
            session.stage = WorkflowStage.INTAKE

        if command.message.strip():
            self._append_turn(session, "user", command.message.strip())

        changes = ProfileChanges()
        if command.goal_known is not None:
            session.goal_known = command.goal_known
            if command.goal_known is False:
                session.target_direction = None
                session.selected_direction = None
                changes.clear_selected_direction = True
        if command.target_direction:
            direction = command.target_direction.strip()
            session.target_direction = direction
            session.selected_direction = direction
            session.goal_known = True
            changes.selected_direction = direction
        if command.profile_updates and not command.profile_updates.is_empty():
            changes.updates = command.profile_updates
        if command.selected_direction:
            direction = command.selected_direction.strip()
            session.target_direction = direction
            session.selected_direction = direction
            session.goal_known = True
            changes.selected_direction = direction
        if command.support_format is not None:
            session.support_format = command.support_format
            changes.support_format = command.support_format

        if self._should_extract(session, command):
            extraction = await self._extract_intake(session, command.message)
            if extraction and extraction.confidence >= INTAKE_CONFIDENCE_THRESHOLD:
                self._apply_extraction_changes(changes, session, extraction)

        if not changes.is_empty():
            profile = await self._write_user_data(session, profile, changes)

        await self._advance(session, profile, conversation_id)
        reply = self._build_reply(session)
        self._append_turn(session, "assistant", reply)
        saved = self.sessions.save_session(session)
        return self._turn_result(saved, reply, conversation_id)

    async def select_direction(
        self,
        session_id: str,
        direction: str,
        expected_profile_version: int | None = None,
    ) -> TurnResult:
        session, profile = await self._load(session_id)
        if (
            expected_profile_version is not None
            and expected_profile_version != profile.profile_version
        ):
            raise VersionConflictError(
                profile.user_id,
                expected_profile_version,
                profile.profile_version,
            )
        direction = direction.strip()
        if not direction:
            raise ValueError("Direction must not be empty")
        conversation_id = self._conversation_id()
        self._append_turn(session, "user", f"Selected direction: {direction}")

        rationale = None
        if session.interest_report:
            rationale = next(
                (
                    item.explanation
                    for item in session.interest_report.candidate_directions
                    if item.name.lower() == direction.lower()
                ),
                None,
            )
        session.goal_known = True
        session.target_direction = direction
        session.selected_direction = direction
        changes = ProfileChanges(
            selected_direction=direction,
            selected_direction_rationale=rationale,
        )
        profile = await self._write_user_data(session, profile, changes)

        await self._advance(session, profile, conversation_id)
        reply = self._build_reply(session)
        self._append_turn(session, "assistant", reply)
        saved = self.sessions.save_session(session)
        return self._turn_result(saved, reply, conversation_id)

    async def set_support_format(
        self,
        session_id: str,
        support_format: SupportFormat,
        expected_profile_version: int | None = None,
    ) -> TurnResult:
        session, profile = await self._load(session_id)
        if (
            expected_profile_version is not None
            and expected_profile_version != profile.profile_version
        ):
            raise VersionConflictError(
                profile.user_id,
                expected_profile_version,
                profile.profile_version,
            )
        conversation_id = self._conversation_id()
        self._append_turn(
            session, "user", f"Preferred support format: {support_format.value}"
        )
        session.support_format = support_format
        profile = await self._write_user_data(
            session,
            profile,
            ProfileChanges(support_format=support_format),
        )

        await self._advance(session, profile, conversation_id)
        reply = self._build_reply(session)
        self._append_turn(session, "assistant", reply)
        saved = self.sessions.save_session(session)
        return self._turn_result(saved, reply, conversation_id)

    # Session/profile loading --------------------------------------------------
    async def _load(self, session_id: str) -> tuple[SessionState, UserProfile]:
        session = self.sessions.get_session(session_id)
        if session is None:
            raise NotFoundError(f"Session {session_id} not found")
        snapshot = await self.profile_manager.load_profile(
            LoadProfileRequest(user_id=session.user_id)
        )
        profile = snapshot.profile
        if session.profile_version != snapshot.profile_version:
            session = self._resync_session(session, profile)
        return session, profile

    def _resync_session(
        self, session: SessionState, profile: UserProfile
    ) -> SessionState:
        logger.info(
            "Profile %s changed from version %s to %s; resetting session %s",
            profile.user_id,
            session.profile_version,
            profile.profile_version,
            session.session_id,
        )
        self._clear_derived(session)
        session.profile_version = profile.profile_version
        if (
            profile.selected_direction
            and profile.selected_direction.status == DirectionStatus.CONFIRMED
        ):
            session.selected_direction = profile.selected_direction.name
            session.target_direction = profile.selected_direction.name
            session.goal_known = True
        else:
            session.selected_direction = None
            session.target_direction = None
        session.support_format = profile.support_format
        return self.sessions.save_session(session)

    async def _write_user_data(
        self,
        session: SessionState,
        profile: UserProfile,
        changes: ProfileChanges,
    ) -> UserProfile:
        result = await self.profile_manager.write_profile(
            ProfileWriteRequest(
                user_id=profile.user_id,
                expected_version=profile.profile_version,
                mode=ProfileWriteMode.USER_DATA,
                changes=changes,
            )
        )
        if result.status == ProfileWriteOutcome.REJECTED:
            self._raise_write_error(result, profile.profile_version)
        session.profile_version = result.profile_version
        if result.changed:
            self._clear_derived(session)
        return result.profile or profile

    async def _write_derived(
        self,
        session: SessionState,
        profile: UserProfile,
    ) -> bool:
        result = await self.profile_manager.write_profile(
            ProfileWriteRequest(
                user_id=profile.user_id,
                expected_version=profile.profile_version,
                mode=ProfileWriteMode.DERIVED,
                derived_state=ProfileDerivedState(
                    interest_report=session.interest_report,
                    competency_report=session.competency_report,
                    recommendation=session.recommendation,
                ),
            )
        )
        if result.status == ProfileWriteOutcome.REJECTED:
            self._fail(session, result.reason or "Profile write failed")
            return False
        session.profile_version = result.profile_version
        return True

    @staticmethod
    def _raise_write_error(result: ProfileWriteResult, expected_version: int) -> None:
        if result.actual_version is not None:
            raise VersionConflictError(
                result.user_id, expected_version, result.actual_version
            )
        raise NotFoundError(result.reason or f"Profile {result.user_id} not found")

    @staticmethod
    def _clear_derived(session: SessionState) -> None:
        session.interest_report = None
        session.competency_report = None
        session.recommendation = None
        session.gap_analysis_direction = None
        session.pending_questions = []
        session.last_error = None
        session.stage = WorkflowStage.INTAKE

    # Intake -------------------------------------------------------------------
    def _should_extract(self, session: SessionState, command: MessageCommand) -> bool:
        if not command.message.strip():
            return False
        if (
            command.profile_updates is not None
            or command.goal_known is not None
            or command.target_direction
            or command.selected_direction
            or command.support_format is not None
        ):
            return False
        return session.stage in {
            WorkflowStage.INTAKE,
            WorkflowStage.AWAITING_CLARIFICATION,
            WorkflowStage.AWAITING_DIRECTION,
            WorkflowStage.AWAITING_FORMAT,
            WorkflowStage.FAILED,
        }

    async def _extract_intake(
        self, session: SessionState, message: str
    ) -> IntakeExtraction | None:
        candidates = []
        if session.interest_report:
            candidates = [
                item.name for item in session.interest_report.candidate_directions
            ]
        context = {
            "message": message,
            "stage": session.stage.value,
            "goalKnown": session.goal_known,
            "targetDirection": session.target_direction,
            "candidateDirections": candidates,
            "supportFormat": (
                session.support_format.value if session.support_format else None
            ),
        }
        try:
            return await generate_model(
                self.llm,
                action="intake",
                system_prompt=self.intake_system_prompt,
                context=context,
                schema=IntakeExtraction,
                temperature=0.0,
            )
        except LLMError as exc:
            logger.warning("Intake extraction failed: %s", exc)
            return None

    def _apply_extraction_changes(
        self,
        changes: ProfileChanges,
        session: SessionState,
        extraction: IntakeExtraction,
    ) -> None:
        if extraction.goal_known is not None and not session.selected_direction:
            session.goal_known = extraction.goal_known
            if extraction.goal_known is False:
                session.target_direction = None
                session.selected_direction = None
                changes.clear_selected_direction = True
        if extraction.target_direction:
            direction = extraction.target_direction.strip()
            if direction:
                session.target_direction = direction
                session.selected_direction = direction
                session.goal_known = True
                changes.selected_direction = direction
        if extraction.selected_direction:
            direction = extraction.selected_direction.strip()
            if direction:
                session.target_direction = direction
                session.selected_direction = direction
                session.goal_known = True
                changes.selected_direction = direction
        if extraction.support_format is not None:
            session.support_format = extraction.support_format
            changes.support_format = extraction.support_format
        if not extraction.profile_updates.is_empty():
            changes.updates = extraction.profile_updates

    # Workflow -----------------------------------------------------------------
    async def _advance(
        self,
        session: SessionState,
        profile: UserProfile,
        conversation_id: str,
    ) -> None:
        session.last_error = None

        if session.goal_known is None:
            session.stage = WorkflowStage.AWAITING_CLARIFICATION
            session.pending_questions = [GOAL_QUESTION]
            return

        if session.goal_known is True and not session.selected_direction:
            if not session.target_direction:
                session.stage = WorkflowStage.AWAITING_CLARIFICATION
                session.pending_questions = [DIRECTION_QUESTION]
                return
            direction = session.target_direction
            session.selected_direction = direction
            profile = await self._write_user_data(
                session,
                profile,
                ProfileChanges(selected_direction=direction),
            )

        if session.selected_direction:
            await self._continue_with_direction(session, profile, conversation_id)
            return

        await self._run_discovery(session, profile, conversation_id)

    async def _continue_with_direction(
        self,
        session: SessionState,
        profile: UserProfile,
        conversation_id: str,
    ) -> None:
        if profile.support_format is None:
            session.stage = WorkflowStage.AWAITING_FORMAT
            session.pending_questions = [FORMAT_QUESTION]
            return

        if not await self._ensure_gap_report(session, profile, conversation_id):
            return
        await self._run_plan(session, profile, conversation_id)

    async def _run_discovery(
        self,
        session: SessionState,
        profile: UserProfile,
        conversation_id: str,
    ) -> None:
        session.stage = WorkflowStage.ASSESSING
        tasks: list[tuple[str, Any]] = []

        if not self._interest_report_is_current(session, profile):
            interest_context = InterestContext(
                user_id=profile.user_id,
                session_id=session.session_id,
                profile_version=profile.profile_version,
                conversation_id=conversation_id,
                interests=profile.interests,
                motivations=profile.motivations,
                preferred_tasks=profile.preferred_tasks,
                constraints=profile.constraints,
                preferred_environment=profile.preferred_environment,
                target_direction=session.target_direction,
            )
            tasks.append(("interest", self.interest_agent.assess(interest_context)))

        if not self._discovery_competency_is_current(session, profile):
            competency_context = CompetencyContext(
                user_id=profile.user_id,
                session_id=session.session_id,
                profile_version=profile.profile_version,
                conversation_id=conversation_id,
                work_experience=profile.work_experience,
                declared_skills=profile.declared_skills,
                target_competencies=profile.target_competencies,
                target_direction=None,
                include_gaps=False,
            )
            tasks.append(
                ("competency", self.competency_agent.assess(competency_context))
            )

        if tasks:
            results = await asyncio.gather(
                *(task for _, task in tasks), return_exceptions=True
            )
            for (name, _), result in zip(tasks, results):
                if isinstance(result, BaseException):
                    self._fail(
                        session,
                        f"{name} analysis raised an unexpected error: {result}",
                    )
                    return
                if name == "interest":
                    session.interest_report = result
                else:
                    session.competency_report = result
                self._audit(
                    session,
                    name,
                    result.status,
                    result.profile_version,
                    result,
                    conversation_id,
                )

        if not await self._write_derived(session, profile):
            return

        reports = [
            report
            for report in (session.interest_report, session.competency_report)
            if report is not None
        ]
        failed = [report for report in reports if report.status == Status.FAILED]
        if failed:
            self._fail(
                session,
                "; ".join(report.reason or "analysis failed" for report in failed),
            )
            return

        incomplete = [
            report for report in reports if report.status == Status.INCOMPLETE
        ]
        if incomplete:
            missing: list[str] = []
            for report in incomplete:
                missing.extend(report.missing_fields)
            session.stage = WorkflowStage.AWAITING_CLARIFICATION
            session.pending_questions = self._questions_for(missing)
            return

        session.stage = WorkflowStage.AWAITING_DIRECTION
        session.pending_questions = [
            "Which of these directions would you like to pursue?"
        ]

    async def _ensure_gap_report(
        self,
        session: SessionState,
        profile: UserProfile,
        conversation_id: str,
    ) -> bool:
        selected = session.selected_direction
        if (
            selected
            and session.competency_report
            and session.competency_report.status == Status.COMPLETED
            and session.competency_report.profile_version == profile.profile_version
            and session.gap_analysis_direction == selected
        ):
            return True
        if not selected:
            session.stage = WorkflowStage.AWAITING_CLARIFICATION
            session.pending_questions = [DIRECTION_QUESTION]
            return False

        context = CompetencyContext(
            user_id=profile.user_id,
            session_id=session.session_id,
            profile_version=profile.profile_version,
            conversation_id=conversation_id,
            work_experience=profile.work_experience,
            declared_skills=profile.declared_skills,
            target_competencies=profile.target_competencies,
            target_direction=selected,
            include_gaps=True,
        )
        session.stage = WorkflowStage.ASSESSING
        report = await self.competency_agent.assess(context)
        session.competency_report = report
        self._audit(
            session,
            "competency",
            report.status,
            report.profile_version,
            report,
            conversation_id,
        )

        if report.status == Status.FAILED:
            self._fail(
                session,
                report.reason or "The competency analysis failed.",
            )
            return False
        if report.status == Status.INCOMPLETE:
            session.stage = WorkflowStage.AWAITING_CLARIFICATION
            session.pending_questions = self._questions_for(report.missing_fields)
            return False

        if not await self._write_derived(session, profile):
            return False
        session.gap_analysis_direction = selected
        return True

    async def _run_plan(
        self,
        session: SessionState,
        profile: UserProfile,
        conversation_id: str,
    ) -> None:
        if (
            session.recommendation
            and session.recommendation.status == Status.COMPLETED
            and session.recommendation.profile_version == profile.profile_version
            and session.stage == WorkflowStage.COMPLETED
        ):
            return

        if (
            not session.competency_report
            or session.gap_analysis_direction != session.selected_direction
        ):
            if not await self._ensure_gap_report(session, profile, conversation_id):
                return

        interest_report = session.interest_report
        if (
            interest_report is not None
            and interest_report.profile_version != profile.profile_version
        ):
            interest_report = None

        context = RecommendationContext(
            user_id=profile.user_id,
            session_id=session.session_id,
            profile_version=profile.profile_version,
            conversation_id=conversation_id,
            selected_direction=session.selected_direction or "",
            competency_report=session.competency_report,
            interest_report=interest_report,
            support_format=profile.support_format or SupportFormat.ROADMAP,
            interests=profile.interests,
            motivations=profile.motivations,
            preferred_tasks=profile.preferred_tasks,
            constraints=profile.constraints,
        )
        session.stage = WorkflowStage.PLANNING
        result = await self.recommendation_agent.generate(context)
        session.recommendation = result
        self._audit(
            session,
            "recommendation",
            result.status,
            result.profile_version,
            result,
            conversation_id,
        )

        if result.status == Status.FAILED:
            self._fail(
                session,
                result.reason or "The recommendation failed.",
            )
            return
        if result.status == Status.INCOMPLETE:
            session.stage = WorkflowStage.AWAITING_CLARIFICATION
            session.pending_questions = self._questions_for(result.missing_fields)
            return
        if result.profile_version != profile.profile_version:
            self._fail(
                session,
                "The recommendation was generated for an outdated profile version.",
            )
            return

        session.stage = WorkflowStage.COMPLETED
        session.pending_questions = []
        await self._write_derived(session, profile)

    def _interest_report_is_current(
        self, session: SessionState, profile: UserProfile
    ) -> bool:
        report = session.interest_report
        return bool(
            report
            and report.status == Status.COMPLETED
            and report.profile_version == profile.profile_version
        )

    def _discovery_competency_is_current(
        self, session: SessionState, profile: UserProfile
    ) -> bool:
        report = session.competency_report
        return bool(
            report
            and report.status == Status.COMPLETED
            and report.profile_version == profile.profile_version
            and session.gap_analysis_direction is None
        )

    # Helpers ------------------------------------------------------------------
    @staticmethod
    def _questions_for(fields: list[str]) -> list[str]:
        questions: list[str] = []
        seen: set[str] = set()
        for field in fields:
            key = field.strip()
            if not key or key.lower() in seen:
                continue
            seen.add(key.lower())
            questions.append(
                FIELD_QUESTIONS.get(key, f"Please provide information about: {key}.")
            )
        if not questions:
            questions.append(FIELD_QUESTIONS["additionalProfileData"])
        return questions

    def _fail(self, session: SessionState, reason: str) -> None:
        session.stage = WorkflowStage.FAILED
        session.last_error = reason
        session.pending_questions = []

    def _audit(
        self,
        session: SessionState,
        agent: str,
        status: Status,
        profile_version: int,
        report: Any,
        conversation_id: str,
    ) -> None:
        record = AuditRecord(
            conversation_id=conversation_id,
            user_id=session.user_id,
            session_id=session.session_id,
            agent=agent,
            status=status,
            profile_version=profile_version,
            payload=report.model_dump(mode="json", by_alias=True),
        )
        try:
            self.reports.add_report(record)
        except Exception:
            logger.exception("Failed to write audit record for %s", agent)

    @staticmethod
    def _append_turn(session: SessionState, role: str, content: str) -> None:
        session.conversation.append(Turn(role=role, content=content))
        if len(session.conversation) > MAX_CONVERSATION_TURNS:
            session.conversation = session.conversation[-MAX_CONVERSATION_TURNS:]

    @staticmethod
    def _conversation_id() -> str:
        return f"conv-{uuid.uuid4().hex[:12]}"

    def _build_reply(self, session: SessionState) -> str:
        if session.stage == WorkflowStage.FAILED:
            reason = session.last_error or "an unexpected error occurred"
            return (
                "I could not complete the current step because: "
                f"{reason}. You can retry by sending another message."
            )
        if session.stage == WorkflowStage.AWAITING_CLARIFICATION:
            questions = session.pending_questions or [
                FIELD_QUESTIONS["additionalProfileData"]
            ]
            return "I need a little more information:\n" + "\n".join(
                f"- {question}" for question in questions
            )
        if session.stage == WorkflowStage.AWAITING_DIRECTION:
            candidates = self._candidate_directions(session)
            if not candidates:
                return DIRECTION_QUESTION
            lines = [
                "Based on your profile, these directions look plausible:",
            ]
            for index, item in enumerate(candidates, start=1):
                lines.append(f"{index}. {item.name} - {item.explanation}")
            lines.append(
                "Which one would you like to pursue? You can confirm one of these "
                "or name a different direction."
            )
            return "\n".join(lines)
        if session.stage == WorkflowStage.AWAITING_FORMAT:
            return FORMAT_QUESTION
        if session.stage == WorkflowStage.COMPLETED:
            result = session.recommendation
            if result is None:
                return "Your recommendation is ready."
            lines = [
                (
                    "Your plan for "
                    f"{session.selected_direction or 'the selected direction'} "
                    "is ready:"
                ),
            ]
            for step in sorted(result.roadmap, key=lambda item: item.order):
                effort = f" ({step.estimated_effort})" if step.estimated_effort else ""
                lines.append(f"{step.order}. {step.title}{effort}")
                lines.append(f"   {step.description}")
            lines.append("")
            lines.append(f"Why this plan: {result.rationale}")
            if result.sources:
                lines.append("Suggested sources:")
                for source in result.sources:
                    verified = "verified" if source.verified else "not verified"
                    location = f" - {source.url}" if source.url else ""
                    lines.append(f"- {source.title}{location} ({verified})")
            return "\n".join(lines)
        return GOAL_QUESTION

    @staticmethod
    def _candidate_directions(
        session: SessionState,
    ) -> list[CandidateDirection]:
        if not session.interest_report:
            return []
        return list(session.interest_report.candidate_directions)

    def _turn_result(
        self, session: SessionState, reply: str, conversation_id: str
    ) -> TurnResult:
        if session.stage == WorkflowStage.FAILED:
            status = Status.FAILED
        elif session.stage == WorkflowStage.AWAITING_CLARIFICATION:
            status = Status.INCOMPLETE
        else:
            status = Status.COMPLETED
        return TurnResult(
            session_id=session.session_id,
            conversation_id=conversation_id,
            stage=session.stage,
            status=status,
            reply=reply,
            profile_version=session.profile_version,
            pending_questions=session.pending_questions,
            candidate_directions=self._candidate_directions(session),
            interest_report=session.interest_report,
            competency_report=session.competency_report,
            recommendation=session.recommendation,
            selected_direction=session.selected_direction,
            support_format=session.support_format,
            last_error=session.last_error,
        )
