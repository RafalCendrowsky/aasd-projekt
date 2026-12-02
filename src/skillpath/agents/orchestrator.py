import asyncio
import logging
import uuid
from typing import Any

from skillpath.domain.base import utc_now
from skillpath.domain.commands import MessageCommand
from skillpath.domain.enums import DirectionStatus, Status, SupportFormat, WorkflowStage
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
    ProfileReports,
    ProfileUpdateFields,
    RecommendationContext,
    SelectedDirection,
    SessionState,
    Skill,
    SkillAssessment,
    Turn,
    TurnResult,
    UserProfile,
)
from skillpath.ports.llm import LLMPort
from skillpath.ports.repository import (
    ProfileRepository,
    ReportRepository,
    SessionRepository,
)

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
        profiles: ProfileRepository,
        sessions: SessionRepository,
        reports: ReportRepository,
        interest_agent: InterestAgent,
        competency_agent: CompetencyAgent,
        recommendation_agent: RecommendationAgent,
        llm: LLMPort,
    ) -> None:
        self.profiles = profiles
        self.sessions = sessions
        self.reports = reports
        self.interest_agent = interest_agent
        self.competency_agent = competency_agent
        self.recommendation_agent = recommendation_agent
        self.llm = llm
        self.intake_system_prompt = load_prompt("intake.txt")

    # Public operations --------------------------------------------------------
    def create_user(
        self,
        *,
        user_id: str | None = None,
        initial: ProfileUpdateFields | None = None,
    ) -> UserProfile:
        resolved_id = user_id or f"user-{uuid.uuid4().hex[:12]}"
        now = utc_now()
        profile = UserProfile(
            user_id=resolved_id,
            created_at=now,
            updated_at=now,
        )
        if initial is not None:
            self._merge_profile_updates(profile, initial)
        return self.profiles.create_profile(profile)

    def get_profile(self, user_id: str) -> UserProfile:
        profile = self.profiles.get_profile(user_id)
        if profile is None:
            raise NotFoundError(f"Profile {user_id} not found")
        return profile

    def update_profile(
        self,
        user_id: str,
        updates: ProfileUpdateFields,
        expected_version: int,
    ) -> UserProfile:
        profile = self.get_profile(user_id)
        if profile.profile_version != expected_version:
            raise VersionConflictError(
                user_id, expected_version, profile.profile_version
            )
        changed = self._merge_profile_updates(profile, updates)
        if not changed:
            return profile
        profile.reports = ProfileReports()
        profile.potential_gaps = []
        return self.profiles.save_profile(profile, expected_version, bump=True)

    def create_session(self, user_id: str) -> SessionState:
        profile = self.get_profile(user_id)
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
        session, profile = self._load(session_id)
        conversation_id = self._conversation_id()
        if session.stage == WorkflowStage.FAILED:
            session.stage = WorkflowStage.INTAKE

        if command.message.strip():
            self._append_turn(session, "user", command.message.strip())

        profile_changed = False
        if command.goal_known is not None:
            session.goal_known = command.goal_known
            if command.goal_known is False:
                session.target_direction = None
                session.selected_direction = None
                if profile.selected_direction is not None:
                    profile.selected_direction = None
                    profile_changed = True
        if command.target_direction:
            session.target_direction = command.target_direction.strip()
            session.goal_known = True
            profile_changed |= self._set_selected_direction(
                profile, session, command.target_direction
            )

        if command.profile_updates and not command.profile_updates.is_empty():
            profile_changed |= self._merge_profile_updates(
                profile, command.profile_updates
            )
        if command.selected_direction:
            profile_changed |= self._set_selected_direction(
                profile, session, command.selected_direction
            )
        if command.support_format is not None:
            profile_changed |= self._set_support_format(
                profile, session, command.support_format
            )

        if self._should_extract(session, command):
            extraction = await self._extract_intake(session, command.message)
            if extraction and extraction.confidence >= INTAKE_CONFIDENCE_THRESHOLD:
                profile_changed |= self._apply_extraction(profile, session, extraction)

        if profile_changed:
            profile = self._commit_user_profile(profile, session)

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
        session, profile = self._load(session_id)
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
        changed = self._set_selected_direction(
            profile, session, direction, rationale=rationale
        )
        if changed:
            profile = self._commit_user_profile(profile, session)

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
        session, profile = self._load(session_id)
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
        changed = self._set_support_format(profile, session, support_format)
        if changed:
            profile = self._commit_user_profile(profile, session)

        await self._advance(session, profile, conversation_id)
        reply = self._build_reply(session)
        self._append_turn(session, "assistant", reply)
        saved = self.sessions.save_session(session)
        return self._turn_result(saved, reply, conversation_id)

    # Session/profile loading --------------------------------------------------
    def _load(self, session_id: str) -> tuple[SessionState, UserProfile]:
        session = self.sessions.get_session(session_id)
        if session is None:
            raise NotFoundError(f"Session {session_id} not found")
        profile = self.profiles.get_profile(session.user_id)
        if profile is None:
            raise NotFoundError(f"Profile {session.user_id} not found")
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

    def _commit_user_profile(
        self, profile: UserProfile, session: SessionState
    ) -> UserProfile:
        profile.reports = ProfileReports()
        profile.potential_gaps = []
        updated = self.profiles.save_profile(
            profile, profile.profile_version, bump=True
        )
        session.profile_version = updated.profile_version
        self._clear_derived(session)
        return updated

    def _save_derived(
        self, profile: UserProfile, session: SessionState
    ) -> tuple[UserProfile, bool]:
        profile.reports = ProfileReports(
            interest=session.interest_report,
            competency=session.competency_report,
            recommendation=session.recommendation,
        )
        try:
            updated = self.profiles.save_profile(
                profile, profile.profile_version, bump=False
            )
        except VersionConflictError as exc:
            self._fail(session, str(exc))
            return profile, False
        session.profile_version = updated.profile_version
        return updated, True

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

    def _apply_extraction(
        self,
        profile: UserProfile,
        session: SessionState,
        extraction: IntakeExtraction,
    ) -> bool:
        profile_changed = False
        if extraction.goal_known is not None and not session.selected_direction:
            session.goal_known = extraction.goal_known
        if extraction.target_direction:
            session.target_direction = extraction.target_direction.strip()
            session.goal_known = True
            profile_changed |= self._set_selected_direction(
                profile, session, extraction.target_direction
            )
        if extraction.selected_direction:
            profile_changed |= self._set_selected_direction(
                profile, session, extraction.selected_direction
            )
        if extraction.support_format is not None:
            profile_changed |= self._set_support_format(
                profile, session, extraction.support_format
            )
        if not extraction.profile_updates.is_empty():
            profile_changed |= self._merge_profile_updates(
                profile, extraction.profile_updates
            )
        return profile_changed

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
            if self._set_selected_direction(profile, session, session.target_direction):
                profile = self._commit_user_profile(profile, session)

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

        profile, saved = self._save_derived(profile, session)
        if not saved:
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

        session.gap_analysis_direction = selected
        profile.potential_gaps = report.potential_gaps
        if report.transferable_skills:
            profile.transferable_skills = [
                self._skill_from_assessment(item) for item in report.transferable_skills
            ]
        _, saved = self._save_derived(profile, session)
        return saved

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
        self._save_derived(profile, session)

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

    # Profile mutation ---------------------------------------------------------
    def _merge_profile_updates(
        self, profile: UserProfile, updates: ProfileUpdateFields
    ) -> bool:
        changed = False
        if updates.work_experience is not None:
            if profile.work_experience != updates.work_experience:
                profile.work_experience = updates.work_experience
                changed = True
        if updates.declared_skills is not None:
            merged, skills_changed = self._merge_skills(
                profile.declared_skills, updates.declared_skills
            )
            if skills_changed:
                profile.declared_skills = merged
                changed = True
        if updates.transferable_skills is not None:
            merged, skills_changed = self._merge_skills(
                profile.transferable_skills, updates.transferable_skills
            )
            if skills_changed:
                profile.transferable_skills = merged
                changed = True
        for field_name in (
            "interests",
            "motivations",
            "preferred_tasks",
            "constraints",
            "target_competencies",
            "notes",
        ):
            values = getattr(updates, field_name)
            if values is not None:
                merged, list_changed = self._merge_strings(
                    getattr(profile, field_name), values
                )
                if list_changed:
                    setattr(profile, field_name, merged)
                    changed = True
        if updates.preferred_environment is not None:
            if profile.preferred_environment != updates.preferred_environment:
                profile.preferred_environment = updates.preferred_environment
                changed = True
        return changed

    @staticmethod
    def _merge_skills(
        existing: list[Skill], incoming: list[Skill]
    ) -> tuple[list[Skill], bool]:
        result = list(existing)
        index = {skill.name.strip().lower(): i for i, skill in enumerate(result)}
        changed = False
        for skill in incoming:
            key = skill.name.strip().lower()
            if not key:
                continue
            if key in index:
                if result[index[key]] != skill:
                    result[index[key]] = skill
                    changed = True
            else:
                index[key] = len(result)
                result.append(skill)
                changed = True
        return result, changed

    @staticmethod
    def _merge_strings(
        existing: list[str], incoming: list[str]
    ) -> tuple[list[str], bool]:
        result = list(existing)
        seen = {item.strip().lower() for item in result}
        changed = False
        for item in incoming:
            cleaned = item.strip()
            if not cleaned:
                continue
            key = cleaned.lower()
            if key in seen:
                continue
            seen.add(key)
            result.append(cleaned)
            changed = True
        return result, changed

    def _set_selected_direction(
        self,
        profile: UserProfile,
        session: SessionState,
        direction: str,
        rationale: str | None = None,
    ) -> bool:
        cleaned = direction.strip()
        if not cleaned:
            return False
        session.goal_known = True
        session.target_direction = cleaned
        session.selected_direction = cleaned
        current = profile.selected_direction
        if (
            current is not None
            and current.name.lower() == cleaned.lower()
            and current.status == DirectionStatus.CONFIRMED
        ):
            return False
        profile.selected_direction = SelectedDirection(
            name=cleaned,
            status=DirectionStatus.CONFIRMED,
            rationale=rationale,
            confirmed_at=utc_now(),
        )
        return True

    def _set_support_format(
        self,
        profile: UserProfile,
        session: SessionState,
        support_format: SupportFormat,
    ) -> bool:
        session.support_format = support_format
        if profile.support_format == support_format:
            return False
        profile.support_format = support_format
        return True

    # Helpers ------------------------------------------------------------------
    @staticmethod
    def _skill_from_assessment(item: SkillAssessment) -> Skill:
        return Skill(
            name=item.name,
            level=item.level,
            evidence=item.evidence,
        )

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
