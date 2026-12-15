"""FastAPI 진입점. 실행: uvicorn app.main:app --reload (backend/ 폴더에서)."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, define, define_more, deliver, develop, discover, questions
from app.core.config import Settings, get_settings
from app.core.db import init_engine
from app.deps import build_state

logging.basicConfig(level=logging.INFO)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_engine(settings.database_url)
        # 임베딩 모델은 여기서 한 번만 로드한다.
        app.state.app_state = build_state(settings)
        yield

    app = FastAPI(title="Idea Garden API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    for r in (
        auth.router,
        discover.router,
        define.router,
        define_more.router,
        develop.router,
        deliver.router,
        questions.router,
    ):
        app.include_router(r, prefix="/api")

    @app.get("/api/health")
    def health():
        return {"ok": True, "llm_mode": settings.llm_mode, "embedder": settings.embedder}

    return app


app = create_app()
