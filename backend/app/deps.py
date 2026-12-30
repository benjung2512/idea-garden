"""앱 전역 객체 (서버 시작 시 한 번 만든다): 임베딩 모델, 라우터, 프롬프트, LLM 클라이언트."""
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.core.config import Settings
from app.core.db import get_db
from app.llm.base import Provider
from app.llm.client import LLMClient, ModelsConfig
from app.llm.fake import FakeProvider
from app.llm.gemini import GeminiProvider
from app.llm.openai_provider import OpenAIProvider
from app.ml.embedder import E5Embedder, Embedder, FakeEmbedder, GeminiEmbedder
from app.models import QuestionLog
from app.prompts import PromptLibrary
from app.router import Router
from app.services.extract.jobs import JobRunner
from app.services.mindmap.embed import MapEmbedder


@dataclass
class AppState:
    settings: Settings
    embedder: Embedder
    router: Router
    prompts: PromptLibrary
    llm: LLMClient
    map_embedder: MapEmbedder
    extract: JobRunner


def spent_this_month(providers: set[str]) -> float:
    """question_logs에서 유료 제공사의 이번 달(UTC) 비용 합계."""
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    db = next(get_db())
    try:
        total = db.scalar(
            select(func.coalesce(func.sum(QuestionLog.cost_estimate), 0.0)).where(
                QuestionLog.model_provider.in_(providers),
                QuestionLog.created_at >= month_start,
            )
        )
        return float(total or 0.0)
    finally:
        db.close()


def spent_total(providers: set[str]) -> float:
    """question_logs에서 유료 제공사에 지금까지 쓴 비용 합계."""
    db = next(get_db())
    try:
        return float(db.scalar(select(func.coalesce(func.sum(QuestionLog.cost_estimate), 0.0)).where(QuestionLog.model_provider.in_(providers))) or 0.0)
    finally:
        db.close()


def build_state(settings: Settings) -> AppState:
    models_cfg = ModelsConfig.load(settings.config_dir / "models.yaml")
    providers: dict[str, Provider]
    if settings.llm_mode == "fake":
        fake = FakeProvider()
        providers = {"fake": fake}
        models_cfg.tiers = {t: [{"provider": "fake", "model": "fake"}] for t in models_cfg.tiers}
    else:
        providers = {
            "gemini": GeminiProvider(settings.gemini_api_key, settings.llm_timeout_sec),
            "openai": OpenAIProvider(settings.openai_api_key, settings.llm_timeout_sec),
        }
    llm = LLMClient(
        providers=providers,
        config=models_cfg,
        monthly_budget_usd=settings.openai_monthly_budget_usd,
        spent_this_month=spent_this_month,
        alert_ratio=settings.budget_alert_ratio,
        credit_usd=settings.openai_credit_usd,
        spent_total=spent_total,
    )
    embedder: Embedder
    if settings.embedder == "fake":
        embedder = FakeEmbedder()
    elif settings.embedder == "gemini":  # 메모리가 작은 임시 서버용 (Render)
        embedder = GeminiEmbedder(settings.gemini_api_key)
    else:
        embedder = E5Embedder(settings.embedding_model)
    return AppState(
        settings=settings,
        embedder=embedder,
        router=Router(settings.config_dir / "routing.yaml"),
        prompts=PromptLibrary(settings.prompts_dir),
        llm=llm,
        map_embedder=MapEmbedder(settings.mindmap_model_dir),
        extract=JobRunner(settings.extract_model_dir),
    )
