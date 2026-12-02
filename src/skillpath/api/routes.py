from fastapi import APIRouter, Depends, Request, status

from skillpath.agents.competency import CompetencyAgent
from skillpath.agents.interest import InterestAgent
from skillpath.agents.orchestrator import OrchestratorAgent
from skillpath.agents.recommendation import RecommendationAgent
from skillpath.domain.commands import MessageCommand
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
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> UserProfile:
    initial = ProfileUpdateFields(
        **payload.model_dump(exclude={"user_id"}, by_alias=False)
    )
    return await orchestrator.create_user(
        user_id=payload.user_id,
        initial=initial,
    )


@router.get("/users/{user_id}/profile", response_model=UserProfile)
async def get_profile(
    user_id: str,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> UserProfile:
    return await orchestrator.get_profile(user_id)


@router.put("/users/{user_id}/profile", response_model=UserProfile)
async def update_profile(
    user_id: str,
    payload: UpdateProfileRequest,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> UserProfile:
    updates = ProfileUpdateFields(
        **payload.model_dump(exclude={"expected_version"}, by_alias=False)
    )
    return await orchestrator.update_profile(
        user_id,
        updates,
        expected_version=payload.expected_version,
    )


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
