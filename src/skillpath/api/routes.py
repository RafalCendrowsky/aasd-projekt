from fastapi import APIRouter, Depends, Request, status

from skillpath.agents.competency import CompetencyAgent
from skillpath.agents.interest import InterestAgent
from skillpath.agents.orchestrator import OrchestratorAgent
from skillpath.agents.profile_manager import ProfileManager
from skillpath.agents.recommendation import RecommendationAgent
from skillpath.domain.commands import MessageCommand
from skillpath.domain.enums import ProfileWriteMode, ProfileWriteOutcome
from skillpath.domain.errors import NotFoundError, VersionConflictError
from skillpath.domain.models import (
    AuditRecord,
    CompetencyContext,
    CompetencyReport,
    InterestContext,
    InterestReport,
    ProfileUpdateFields,
    RecommendationContext,
    RecommendationResult,
    SessionState,
    TurnResult,
    UserProfile,
)
from skillpath.domain.profile_messages import (
    CreateProfileRequest,
    LoadProfileRequest,
    ProfileChanges,
    ProfileWriteRequest,
)

from .schemas import (
    CreateUserRequest,
    DirectionRequest,
    HealthResponse,
    MessageRequest,
    SupportFormatRequest,
    UpdateProfileRequest,
)

router = APIRouter()


def get_orchestrator(request: Request) -> OrchestratorAgent:
    return request.app.state.orchestrator


def get_profile_manager(request: Request) -> ProfileManager:
    return request.app.state.profile_manager


def get_interest_agent(request: Request) -> InterestAgent:
    return request.app.state.interest_agent


def get_competency_agent(request: Request) -> CompetencyAgent:
    return request.app.state.competency_agent


def get_recommendation_agent(request: Request) -> RecommendationAgent:
    return request.app.state.recommendation_agent


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    settings = request.app.state.settings
    return HealthResponse(
        status="ok",
        llm_provider=settings.llm_provider,
        app_name=settings.app_name,
    )


@router.post(
    "/users",
    response_model=UserProfile,
    status_code=status.HTTP_201_CREATED,
)
async def create_user(
    payload: CreateUserRequest,
    profile_manager: ProfileManager = Depends(get_profile_manager),
) -> UserProfile:
    initial = ProfileUpdateFields(
        **payload.model_dump(exclude={"user_id"}, by_alias=False)
    )
    snapshot = await profile_manager.create_profile(
        CreateProfileRequest(user_id=payload.user_id, initial=initial)
    )
    return snapshot.profile


@router.get("/users/{user_id}/profile", response_model=UserProfile)
async def get_profile(
    user_id: str,
    profile_manager: ProfileManager = Depends(get_profile_manager),
) -> UserProfile:
    snapshot = await profile_manager.load_profile(LoadProfileRequest(user_id=user_id))
    return snapshot.profile


@router.put("/users/{user_id}/profile", response_model=UserProfile)
async def update_profile(
    user_id: str,
    payload: UpdateProfileRequest,
    profile_manager: ProfileManager = Depends(get_profile_manager),
) -> UserProfile:
    updates = ProfileUpdateFields(
        **payload.model_dump(exclude={"expected_version"}, by_alias=False)
    )
    result = await profile_manager.write_profile(
        ProfileWriteRequest(
            user_id=user_id,
            expected_version=payload.expected_version,
            mode=ProfileWriteMode.USER_DATA,
            changes=ProfileChanges(updates=updates),
        )
    )
    if result.status == ProfileWriteOutcome.REJECTED:
        if result.actual_version is not None:
            raise VersionConflictError(
                user_id, payload.expected_version, result.actual_version
            )
        raise NotFoundError(result.reason or f"Profile {user_id} not found")
    if result.profile is None:
        raise NotFoundError(f"Profile {user_id} not found")
    return result.profile


@router.post(
    "/users/{user_id}/sessions",
    response_model=SessionState,
    status_code=status.HTTP_201_CREATED,
)
async def create_session(
    user_id: str,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> SessionState:
    return await orchestrator.create_session(user_id)


@router.get("/sessions/{session_id}", response_model=SessionState)
def get_session(
    session_id: str,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> SessionState:
    return orchestrator.get_session(session_id)


@router.get("/sessions/{session_id}/reports", response_model=list[AuditRecord])
def list_reports(
    session_id: str,
    request: Request,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> list[AuditRecord]:
    orchestrator.get_session(session_id)
    return request.app.state.store.list_reports(session_id)


@router.post("/sessions/{session_id}/messages", response_model=TurnResult)
async def send_message(
    session_id: str,
    payload: MessageRequest,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> TurnResult:
    command = MessageCommand(
        message=payload.message,
        goal_known=payload.goal_known,
        target_direction=payload.target_direction,
        selected_direction=payload.selected_direction,
        support_format=payload.support_format,
        profile_updates=payload.profile_updates,
    )
    return await orchestrator.handle_message(session_id, command)


@router.post("/sessions/{session_id}/direction", response_model=TurnResult)
async def select_direction(
    session_id: str,
    payload: DirectionRequest,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> TurnResult:
    return await orchestrator.select_direction(
        session_id,
        payload.direction,
        expected_profile_version=payload.expected_profile_version,
    )


@router.post("/sessions/{session_id}/support-format", response_model=TurnResult)
async def set_support_format(
    session_id: str,
    payload: SupportFormatRequest,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> TurnResult:
    return await orchestrator.set_support_format(
        session_id,
        payload.support_format,
        expected_profile_version=payload.expected_profile_version,
    )


@router.post("/analyses/interests", response_model=InterestReport)
async def analyse_interests(
    payload: InterestContext,
    agent: InterestAgent = Depends(get_interest_agent),
) -> InterestReport:
    return await agent.assess(payload)


@router.post("/analyses/competencies", response_model=CompetencyReport)
async def analyse_competencies(
    payload: CompetencyContext,
    agent: CompetencyAgent = Depends(get_competency_agent),
) -> CompetencyReport:
    return await agent.assess(payload)


@router.post("/recommendations", response_model=RecommendationResult)
async def recommend(
    payload: RecommendationContext,
    agent: RecommendationAgent = Depends(get_recommendation_agent),
) -> RecommendationResult:
    return await agent.generate(payload)
