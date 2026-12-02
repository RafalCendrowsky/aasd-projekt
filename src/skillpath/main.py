import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from skillpath.adapters.llm.factory import build_llm
from skillpath.adapters.persistence.sqlite import SqliteStore
from skillpath.agents.competency import CompetencyAgent
from skillpath.agents.interest import InterestAgent
from skillpath.agents.orchestrator import OrchestratorAgent
from skillpath.agents.profile_manager import ProfileManager
from skillpath.agents.recommendation import RecommendationAgent
from skillpath.api.routes import router
from skillpath.config import Settings
from skillpath.domain.errors import (
    ConflictError,
    LLMError,
    NotFoundError,
    VersionConflictError,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = app.state.settings
    store = SqliteStore(settings.database_path)
    llm = build_llm(settings)
    profile_manager = ProfileManager(store)
    interest_agent = InterestAgent(llm)
    competency_agent = CompetencyAgent(llm)
    recommendation_agent = RecommendationAgent(llm)
    orchestrator = OrchestratorAgent(
        profile_manager=profile_manager,
        sessions=store,
        reports=store,
        interest_agent=interest_agent,
        competency_agent=competency_agent,
        recommendation_agent=recommendation_agent,
        llm=llm,
    )
    app.state.store = store
    app.state.llm = llm
    app.state.profile_manager = profile_manager
    app.state.interest_agent = interest_agent
    app.state.competency_agent = competency_agent
    app.state.recommendation_agent = recommendation_agent
    app.state.orchestrator = orchestrator
    logger.info(
        "SkillPath started with provider=%s database=%s",
        settings.llm_provider,
        settings.database_path,
    )
    try:
        yield
    finally:
        await llm.aclose()
        store.close()


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings()
    app = FastAPI(
        title=resolved.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = resolved
    app.include_router(router)

    @app.exception_handler(NotFoundError)
    async def not_found_handler(request: Request, exc: NotFoundError):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(VersionConflictError)
    async def version_conflict_handler(request: Request, exc: VersionConflictError):
        return JSONResponse(
            status_code=409,
            content={
                "detail": str(exc),
                "expectedVersion": exc.expected,
                "actualVersion": exc.actual,
            },
        )

    @app.exception_handler(ConflictError)
    async def conflict_handler(request: Request, exc: ConflictError):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    @app.exception_handler(LLMError)
    async def llm_error_handler(request: Request, exc: LLMError):
        return JSONResponse(status_code=502, content={"detail": str(exc)})

    return app


app = create_app()


def run() -> None:
    import uvicorn

    uvicorn.run("skillpath.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    run()
