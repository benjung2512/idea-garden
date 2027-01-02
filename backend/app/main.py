"""FastAPI 진입점. 실행: uvicorn app.main:app --reload (backend/ 폴더에서)."""
import logging
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, define, define_more, deliver, develop, discover, extract, feed, field_tests, meetings, mindmaps, missions, questions, quick, story
from app.core.config import Settings, get_settings
from app.core.db import get_db, init_engine
from app.deps import build_state
from app.services.feed import seed_mock_if_empty

logging.basicConfig(level=logging.INFO)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_engine(settings.database_url)
        # 임베딩 모델은 여기서 한 번만 로드한다.
        app.state.app_state = build_state(settings)
        if settings.feed_autoseed:
            # 피드가 비어 있으면 목업 사례를 넣는다 (테이블이 아직 없으면 건너뜀)
            db = next(get_db())
            try:
                n = seed_mock_if_empty(db, app.state.app_state.embedder)
                if n:
                    logging.getLogger("feed").info("목업 사례 %d개를 넣었어요", n)
            except Exception as e:  # noqa: BLE001
                db.rollback()
                logging.getLogger("feed").warning("목업 사례 적재 건너뜀: %s", e)
            finally:
                db.close()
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
        meetings.router,
        mindmaps.router,
        extract.router,
        discover.router,
        define.router,
        define.idea_router,
        define_more.router,
        develop.router,
        deliver.router,
        field_tests.router,
        quick.router,
        missions.router,
        feed.router,
        questions.router,
        story.router,
    ):
        app.include_router(r, prefix="/api")

    @app.get("/api/health")
    def health():
        return {"ok": True, "llm_mode": settings.llm_mode, "embedder": settings.embedder}

    if settings.static_dir and (settings.static_dir / "index.html").exists():
        mount_spa(app, settings.static_dir)

    return app


def mount_spa(app: FastAPI, root: Path) -> None:
    """프론트 빌드 결과를 내준다. 파일이 있으면 그 파일, 없으면 index.html(앱 안 경로)."""
    root = root.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(status_code=404)
        f = (root / path).resolve()
        if path and f.is_file() and f.is_relative_to(root):
            # 해시가 붙은 빌드 파일은 오래 캐시, 나머지(서비스 워커 등)는 매번 확인
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(f, headers={"Cache-Control": cache})
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})


app = create_app()
