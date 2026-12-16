from fastapi import APIRouter, Depends, Request, Response, status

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
    RecommendationContext,
    RecommendationResult,
    SessionState,
    TurnResult,
    UserProfile,
)

from .schemas import (
    CreateSessionRequest,
    CreateUserRequest,
    HealthResponse,
    MessageRequest,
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
    return await orchestrator.create_user(user_id=payload.user_id)


@router.get("/users/{user_id}/profile", response_model=UserProfile)
async def get_profile(
    user_id: str,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> UserProfile:
    return await orchestrator.get_profile(user_id)


@router.post(
    "/users/{user_id}/sessions",
    response_model=SessionState,
    status_code=status.HTTP_201_CREATED,
)
async def create_session(
    user_id: str,
    payload: CreateSessionRequest | None = None,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> SessionState:
    return await orchestrator.create_session(
        user_id, goal_known=payload.goal_known if payload else None
    )


@router.get("/users/{user_id}/sessions", response_model=list[SessionState])
async def list_user_sessions(
    user_id: str,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> list[SessionState]:
    return await orchestrator.list_user_sessions(user_id)


@router.get("/sessions/{session_id}", response_model=SessionState)
def get_session(
    session_id: str,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> SessionState:
    return orchestrator.get_session(session_id)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: str, request: Request) -> Response:
    request.app.state.store.delete_session(session_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sessions/{session_id}/reports", response_model=list[AuditRecord])
def list_reports(
    session_id: str,
    request: Request,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> list[AuditRecord]:
    orchestrator.get_session(session_id)
    return request.app.state.store.list_reports(session_id)


@router.post("/sessions/{session_id}/message", response_model=TurnResult)
async def send_message(
    session_id: str,
    payload: MessageRequest,
    orchestrator: OrchestratorAgent = Depends(get_orchestrator),
) -> TurnResult:
    command = MessageCommand(message=payload.message)
    return await orchestrator.handle_message(session_id, command)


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
