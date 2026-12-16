import asyncio
import logging
import re
import uuid
from typing import Any

from skillpath.domain.base import utc_now
from skillpath.domain.commands import MessageCommand
from skillpath.domain.enums import (
    DirectionStatus,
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
    CompetencyContext,
    IntakeExtraction,
    InterestContext,
    ProfileUpdateFields,
    RecommendationContext,
    SessionState,
    TurnResult,
    UserProfile,
)
from skillpath.domain.profile_messages import ProfileChanges, ProfileDerivedState
from skillpath.ports.llm import LLMPort
from skillpath.ports.profile_manager import ProfileManagerPort
from skillpath.ports.repository import ReportRepository, SessionRepository

from .competency import CompetencyAgent
from .generation import StructuredChain
from .interest import InterestAgent
from .prompts import load_prompt
from .recommendation import RecommendationAgent
from .replies import (
    DIRECTION_QUESTION,
    FORMAT_CHOICE_QUESTION,
    GOAL_QUESTION,
    GeneratedReply,
    build_reply,
    candidate_directions,
    next_format_question,
    questions_for,
)

logger = logging.getLogger(__name__)

INTAKE_CONFIDENCE_THRESHOLD = 0.5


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
        self.intake_chain = StructuredChain(llm)
        self.intake_system_prompt = load_prompt("intake.txt")
        self.reply_system_prompt = load_prompt("reply.txt")

    # Public operations --------------------------------------------------------
    async def create_user(
        self,
        *,
        user_id: str | None = None,
        initial: ProfileUpdateFields | None = None,
    ) -> UserProfile:
        return await self.profile_manager.create(user_id=user_id, initial=initial)

    async def get_profile(self, user_id: str) -> UserProfile:
        return await self.profile_manager.load(user_id)

    async def update_profile(
        self,
        user_id: str,
        updates: ProfileUpdateFields,
        expected_version: int,
    ) -> UserProfile:
        return await self.profile_manager.update_user_data(
            user_id,
            expected_version,
            ProfileChanges(updates=updates),
        )

    async def create_session(
        self, user_id: str, *, goal_known: bool | None = None
    ) -> SessionState:
        profile = await self._get_or_create_profile(user_id)
        now = utc_now()
        effective_goal_known = (
            goal_known
            if goal_known is not None
            else True
            if profile.selected_direction
            else None
        )
        use_saved_direction = effective_goal_known is not False
        session = SessionState(
            session_id=f"session-{uuid.uuid4().hex[:12]}",
            user_id=user_id,
            profile_version=profile.profile_version,
            goal_known=effective_goal_known,
            target_direction=(
                profile.selected_direction.name
                if use_saved_direction and profile.selected_direction
                else None
            ),
            selected_direction=(
                profile.selected_direction.name
                if use_saved_direction and profile.selected_direction
                else None
            ),
            support_format=profile.support_format,
            created_at=now,
            updated_at=now,
        )
        return self.sessions.create_session(session)

    async def list_user_sessions(self, user_id: str) -> list[SessionState]:
        await self.profile_manager.load(user_id)
        return self.sessions.list_sessions(user_id)

    def get_session(self, session_id: str) -> SessionState:
        session = self.sessions.get_session(session_id)
        if session is None:
            raise NotFoundError(f"Session {session_id} not found")
        return session

    async def handle_message(
        self, session_id: str, command: MessageCommand
    ) -> TurnResult:
        session, profile = await self._load(session_id)
        previous_stage = session.stage
        previous_pending_questions = list(session.pending_questions)
        previous_selected_direction = session.selected_direction
        skip_format = (
            previous_stage == WorkflowStage.AWAITING_FORMAT
            and _is_skip_answer(command.message)
        )
        if session.stage == WorkflowStage.FAILED:
            session.stage = WorkflowStage.INTAKE

        if command.message.strip():
            session.append_turn("user", command.message.strip())

        changes = command.apply_to(session)
        if self._should_extract(session, command) and not skip_format:
            extraction = await self._extract_intake(session, command.message)
            if extraction is None:
                session.mark_failed("Unable to interpret the message. Please retry.")
                return await self._finalize_turn(session, profile, advance=False)
            elif (
                extraction.confidence < INTAKE_CONFIDENCE_THRESHOLD
            ):
                session.stage = WorkflowStage.AWAITING_CLARIFICATION
                session.pending_questions = [
                    "Could you clarify what you would like to do next?"
                ]
                return await self._finalize_turn(
                    session, profile, advance=False
                )
            elif extraction.confidence >= INTAKE_CONFIDENCE_THRESHOLD:
                extraction.apply_to(session, changes)

        defaulted_format = (
            previous_stage == WorkflowStage.AWAITING_FORMAT
            and session.selected_direction == previous_selected_direction
            and session.support_format is None
            and (skip_format or FORMAT_CHOICE_QUESTION in previous_pending_questions)
        )
        if defaulted_format:
            session.support_format = SupportFormat.ROADMAP
            changes.support_format = SupportFormat.ROADMAP

        if not changes.is_empty():
            profile = await self._write_user_data(session, profile, changes)
            if (
                previous_stage == WorkflowStage.AWAITING_FORMAT
                and session.selected_direction == previous_selected_direction
                and session.support_format is None
            ):
                session.pending_questions = previous_pending_questions

        return await self._finalize_turn(
            session,
            profile,
            defaulted_format=defaulted_format,
        )

    async def select_direction(
        self,
        session_id: str,
        direction: str,
        expected_profile_version: int | None = None,
    ) -> TurnResult:
        session, profile = await self._load(session_id)
        self._assert_expected_version(profile, expected_profile_version)
        direction = direction.strip()
        if not direction:
            raise ValueError("Direction must not be empty")
        session.append_turn("user", f"Selected direction: {direction}")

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
        if session.stage == WorkflowStage.AWAITING_DIRECTION:
            if not await self._ensure_gap_report(session, profile):
                return await self._finalize_turn(
                    session, profile, advance=False, honor_pending=True
                )
            skills = [gap.skill for gap in session.competency_report.potential_gaps]
            if not skills:
                skills = profile.target_competencies
            skills_text = ", ".join(skills) if skills else "the core skills for this direction"
            session.stage = WorkflowStage.AWAITING_CLARIFICATION
            session.pending_questions = [
                f"For {direction}, useful skills include {skills_text}. Which of these "
                "competencies do you already have, and at what level? You can also "
                "mention related skills or say if you are starting from scratch."
            ]
            return await self._finalize_turn(
                session, profile, advance=False, honor_pending=True
            )
        return await self._finalize_turn(session, profile)

    async def set_support_format(
        self,
        session_id: str,
        support_format: SupportFormat,
        expected_profile_version: int | None = None,
    ) -> TurnResult:
        session, profile = await self._load(session_id)
        self._assert_expected_version(profile, expected_profile_version)
        session.append_turn("user", f"Preferred support format: {support_format.value}")
        session.support_format = support_format
        profile = await self._write_user_data(
            session,
            profile,
            ProfileChanges(support_format=support_format),
        )
        return await self._finalize_turn(session, profile)

    # Session/profile loading --------------------------------------------------
    async def _get_or_create_profile(self, user_id: str) -> UserProfile:
        try:
            return await self.profile_manager.load(user_id)
        except NotFoundError:
            return await self.profile_manager.create(user_id=user_id)

    async def _load(self, session_id: str) -> tuple[SessionState, UserProfile]:
        session = self.sessions.get_session(session_id)
        if session is None:
            raise NotFoundError(f"Session {session_id} not found")
        if session.stage == WorkflowStage.AWAITING_COMPETENCY_CHECK:
            session.stage = WorkflowStage.INTAKE
            session.pending_questions = []
        profile = await self.profile_manager.load(session.user_id)
        if session.profile_version != profile.profile_version:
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
        session.reset_derived()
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
            if session.goal_known is True:
                session.goal_known = None
        session.support_format = profile.support_format
        return self.sessions.save_session(session)

    @staticmethod
    def _assert_expected_version(
        profile: UserProfile, expected_version: int | None
    ) -> None:
        if expected_version is not None and expected_version != profile.profile_version:
            raise VersionConflictError(
                profile.user_id,
                expected_version,
                profile.profile_version,
            )

    async def _write_user_data(
        self,
        session: SessionState,
        profile: UserProfile,
        changes: ProfileChanges,
    ) -> UserProfile:
        updated = await self.profile_manager.update_user_data(
            profile.user_id,
            profile.profile_version,
            changes,
        )
        session.profile_version = updated.profile_version
        if updated.profile_version != profile.profile_version:
            session.reset_derived()
        return updated

    async def _write_derived(
        self,
        session: SessionState,
        profile: UserProfile,
    ) -> bool:
        try:
            updated = await self.profile_manager.update_derived(
                profile.user_id,
                profile.profile_version,
                ProfileDerivedState(
                    interest_report=session.interest_report,
                    competency_report=session.competency_report,
                    recommendation=session.recommendation,
                ),
            )
        except (VersionConflictError, NotFoundError) as exc:
            session.mark_failed(str(exc))
            return False
        session.profile_version = updated.profile_version
        return True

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
            WorkflowStage.COMPLETED,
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
            "selectedDirection": session.selected_direction,
            "candidateDirections": candidates,
            "pendingQuestions": session.pending_questions,
            "recentTurns": [
                {"role": turn.role, "content": turn.content}
                for turn in session.conversation[:-1][-10:]
            ],
            "supportFormat": (
                session.support_format.value if session.support_format else None
            ),
        }
        try:
            return await self.intake_chain.invoke(
                action="intake",
                system_prompt=self.intake_system_prompt,
                context=context,
                schema=IntakeExtraction,
                temperature=0.0,
            )
        except LLMError as exc:
            logger.warning("Intake extraction failed: %s", exc)
            return None

    # Workflow -----------------------------------------------------------------
    async def _finalize_turn(
        self,
        session: SessionState,
        profile: UserProfile,
        *,
        advance: bool = True,
        defaulted_format: bool = False,
        honor_pending: bool = False,
    ) -> TurnResult:
        if advance:
            await self._advance(session, profile)
        if honor_pending and session.pending_questions:
            reply = build_reply(session)
        else:
            reply = await self._generate_reply(session)
        if defaulted_format:
            reply = (
                "I'll use a roadmap as a default; "
                "we can change it whenever you like.\n\n" + reply
            )
        session.append_turn("assistant", reply)
        saved = self.sessions.save_session(session)
        return TurnResult.from_session(saved, reply)

    async def _generate_reply(self, session: SessionState) -> str:
        fallback = build_reply(session)
        context = {
            "stage": session.stage.value,
            "pendingQuestions": session.pending_questions,
            "candidateDirections": [
                item.model_dump(mode="json", by_alias=True)
                for item in candidate_directions(session)
            ],
            "selectedDirection": session.selected_direction,
            "supportFormat": (
                session.support_format.value if session.support_format else None
            ),
            "recommendation": (
                session.recommendation.model_dump(mode="json", by_alias=True)
                if session.stage == WorkflowStage.COMPLETED and session.recommendation
                else None
            ),
            "recentTurns": [
                {"role": turn.role, "content": turn.content}
                for turn in session.conversation[-10:]
            ],
            "fallbackReply": fallback,
        }
        try:
            result = await self.intake_chain.invoke(
                action="reply",
                system_prompt=self.reply_system_prompt,
                context=context,
                schema=GeneratedReply,
            )
            return result.reply
        except LLMError as exc:
            logger.warning("Reply generation failed: %s", exc)
            return fallback

    async def _advance(
        self,
        session: SessionState,
        profile: UserProfile,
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
            await self._continue_with_direction(session, profile)
            return

        await self._run_discovery(session, profile)

    async def _continue_with_direction(
        self,
        session: SessionState,
        profile: UserProfile,
    ) -> None:
        if profile.support_format is None:
            session.stage = WorkflowStage.AWAITING_FORMAT
            session.pending_questions = [
                next_format_question(session.pending_questions)
            ]
            return

        if not await self._ensure_gap_report(session, profile):
            return
        await self._run_plan(session, profile)

    async def _run_discovery(
        self,
        session: SessionState,
        profile: UserProfile,
    ) -> None:
        session.stage = WorkflowStage.ASSESSING
        tasks = self._discovery_tasks(session, profile)
        if not await self._execute_analysis_tasks(session, tasks):
            return
        if not await self._write_derived(session, profile):
            return

        reports = [
            report
            for report in (session.interest_report, session.competency_report)
            if report is not None
        ]
        if self._handle_failed_reports(session, reports):
            return
        if self._handle_incomplete_reports(session, reports):
            return

        session.stage = WorkflowStage.AWAITING_DIRECTION
        session.pending_questions = [
            "Which of these directions would you like to pursue?"
        ]

    def _discovery_tasks(
        self,
        session: SessionState,
        profile: UserProfile,
    ) -> list[tuple[str, Any]]:
        tasks: list[tuple[str, Any]] = []
        if not self._interest_report_is_current(session, profile):
            interest_context = InterestContext(
                user_id=profile.user_id,
                session_id=session.session_id,
                profile_version=profile.profile_version,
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
                work_experience=profile.work_experience,
                declared_skills=profile.declared_skills,
                target_competencies=profile.target_competencies,
                target_direction=None,
                include_gaps=False,
            )
            tasks.append(
                ("competency", self.competency_agent.assess(competency_context))
            )
        return tasks

    async def _execute_analysis_tasks(
        self,
        session: SessionState,
        tasks: list[tuple[str, Any]],
    ) -> bool:
        if not tasks:
            return True

        results = await asyncio.gather(
            *(task for _, task in tasks), return_exceptions=True
        )
        for (name, _), result in zip(tasks, results):
            if isinstance(result, BaseException):
                session.mark_failed(
                    f"{name} analysis raised an unexpected error: {result}",
                )
                return False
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
            )
        return True

    def _handle_failed_reports(self, session: SessionState, reports: list[Any]) -> bool:
        failed = [report for report in reports if report.status == Status.FAILED]
        if not failed:
            return False
        session.mark_failed(
            "; ".join(report.reason or "analysis failed" for report in failed),
        )
        return True

    def _handle_incomplete_reports(
        self, session: SessionState, reports: list[Any]
    ) -> bool:
        incomplete = [
            report for report in reports if report.status == Status.INCOMPLETE
        ]
        if not incomplete:
            return False
        missing: list[str] = []
        for report in incomplete:
            missing.extend(report.missing_fields)
        session.stage = WorkflowStage.AWAITING_CLARIFICATION
        session.pending_questions = questions_for(missing)
        return True

    async def _ensure_gap_report(
        self,
        session: SessionState,
        profile: UserProfile,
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
        )

        if _single_report_failed(report):
            session.mark_failed(
                report.reason or "The competency analysis failed.",
            )
            return False
        if _single_report_incomplete(report):
            session.stage = WorkflowStage.AWAITING_CLARIFICATION
            session.pending_questions = questions_for(report.missing_fields)
            return False

        if not await self._write_derived(session, profile):
            return False
        session.gap_analysis_direction = selected
        return True

    async def _run_plan(
        self,
        session: SessionState,
        profile: UserProfile,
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
            if not await self._ensure_gap_report(session, profile):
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
        )

        if result.status == Status.FAILED:
            session.mark_failed(
                result.reason or "The recommendation failed.",
            )
            return
        if result.status == Status.INCOMPLETE:
            session.stage = WorkflowStage.AWAITING_CLARIFICATION
            session.pending_questions = questions_for(result.missing_fields)
            return
        if result.profile_version != profile.profile_version:
            session.mark_failed(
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
    def _audit(
        self,
        session: SessionState,
        agent: str,
        status: Status,
        profile_version: int,
        report: Any,
    ) -> None:
        record = AuditRecord.from_report(
            session=session,
            agent=agent,
            status=status,
            profile_version=profile_version,
            report=report,
        )
        try:
            self.reports.add_report(record)
        except Exception:
            logger.exception("Failed to write audit record for %s", agent)


def _single_report_failed(report: Any) -> bool:
    return report.status == Status.FAILED


def _single_report_incomplete(report: Any) -> bool:
    return report.status == Status.INCOMPLETE


def _is_skip_answer(message: str) -> bool:
    lowered = message.strip().casefold()
    if re.search(
        r"\b(?:don't|do not|not|never)\s+(?:(?:want|prefer) to\s+)?(?:skip|pass)\b",
        lowered,
    ):
        return False
    return bool(
        re.search(
            r"^(?:please\s+)?(?:skip|pass)(?:\s+(?:this|it|that|for now))?[.!?]*$|"
            r"\b(?:skip|pass)\s+(?:this|it|that|the\s+(?:question|exercise|check))\b|"
            r"\b(?:rather|prefer to|want to|let's|can we)\s+(?:skip|pass)\b|"
            r"\b(?:move|moving) on\b|"
            r"\b(?:rather not|prefer not to)\s+(?:answer|do|continue|respond)\b|"
            r"\b(?:don't|do not|doesn't|does not) want to\s+"
            r"(?:answer|do|continue|respond)\b|"
            r"\bleave (?:this|it|that) (?:for now|for later|there)\b",
            lowered,
        )
    )


