"""환경 설정. 값은 .env 또는 환경 변수에서 읽는다 (.env.example 참고)."""
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # DB: 운영은 PostgreSQL + pgvector. 테스트·빠른 로컬 실행은 sqlite도 동작한다.
    database_url: str = "postgresql+psycopg://idea:idea@localhost:5432/idea_garden"

    # 로그인 (베타: 초대 코드 + 닉네임)
    secret_key: str = "change-me"
    invite_codes: str = "BETA2027"  # 쉼표로 여러 개

    # LLM
    llm_mode: str = "live"  # live | fake (fake는 키 없이 고정 질문으로 동작)
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openai_monthly_budget_usd: float = 5.0  # 2026-12-15 결정: 월 5달러
    openai_credit_usd: float = 5.0  # 지금까지 충전한 총액. 다 쓰면 멈추고, 추가로 충전했을 때만 올린다
    budget_alert_ratio: float = 0.8
    llm_timeout_sec: float = 30.0
    mindmap_ai_wait_sec: float = 45.0  # 마인드맵 키워드를 이만큼만 기다리고, 넘으면 AI 없이 만든다
    mindmap_shorten_wait_sec: float = 15.0  # 문장으로 남은 가지를 한 번 더 줄이는 데 쓰는 시간. 넘으면 문장 그대로 둔다
    mindmap_details_wait_sec: float = 45.0  # 세부 내용 정리. 화면은 기다리는 동안 원문에서 고른 것을 보여 준다
    meeting_ai_wait_sec: float = 120.0  # 회의 항목 뽑기(뒤에서 돈다). 넘으면 다시 하거나 직접 적게 한다
    meeting_options_wait_sec: float = 40.0  # 추천 3개. 화면에서 기다린다
    mindmap_focus_wait_sec: float = 25.0  # 고를 중점은 이만큼만 기다리고, 넘으면 큰 가지 이름을 보여 준다

    # 사용자별 하루 AI 질문 한도 (미정, 설정값)
    daily_ai_question_limit: int = 30

    # 5 Whys 답 살피기 (경량, app/services/whys_signal.py). 유사도 범위가 임베딩마다 달라 종류별로 둔다.
    whys_short_min_chars: int = 4  # 띄어쓰기·기호 뺀 글자가 이보다 적으면 "아주 짧은 답"
    whys_repeat_char_overlap: float = 0.6  # 앞 답과 글자 겹침이 이 이상이면 반복
    whys_repeat_sim_e5: float = 0.925  # 2026-12-19 실측: 말 바꿔 쓰기 0.928~0.948, 다른 원인 ≤0.88
    whys_repeat_sim_gemini: float = 0.90  # 실측 전 (Render 임시 서버에서 확인 필요)
    whys_repeat_sim_fake: float = 0.85
    whys_bedrock_sim_e5: float = 0.90  # 2026-12-19 실측: 본성·사회 0.898~0.994, 보통 원인 ≤0.88
    whys_bedrock_sim_gemini: float = 0.85  # 실측 전
    whys_bedrock_sim_fake: float = 1.01  # 가짜 임베딩은 뜻을 모르므로 규칙만 쓴다

    # 리워드 (베타 초기값, 미정): 아이디어 하나 기록할 때마다 적립(하루 상한), AI 이야기 정리 한 번에 사용
    reward_per_idea: int = 1
    reward_idea_daily_max: int = 3
    story_reward_cost: int = 5
    # 새로운 영역 리워드 (베타 초기값, 미정): 발견 카드가 평소 내 생각보다 먼 쪽이면 적립. app/services/new_area.py 참고
    reward_new_area: int = 2
    new_area_daily_max: int = 2  # 하루 적립 횟수
    new_area_min_chars: int = 15  # 이보다 짧은 글은 판단하지 않음
    new_area_min_history: int = 10  # 지난 카드가 이만큼 쌓이기 전엔 판단하지 않음
    new_area_history_window: int = 200  # 최근 몇 장과 비교할지
    new_area_top_percent: float = 15.0  # 내 평소보다 이 %만큼 드물게 멀면 새로운 영역
    new_area_topic_floor_percent: float = 5.0  # 주제와의 거리가 내 평소 하위 이 %보다 멀면 무관한 글로 보고 제외

    # 정보 피드: 비어 있으면 서버 시작 때 목업 사례(data/feed_seed/mock_cases.csv)를 넣는다
    feed_autoseed: bool = True

    # 임베딩
    embedder: str = "e5"  # e5 | gemini(작은 서버용 API) | fake
    embedding_model: str = "intfloat/multilingual-e5-small"

    # 마인드맵 자동 생성용 작은 로컬 모델 폴더 (scripts/fetch_mindmap_model.py로 받는다). 없으면 글자 겹침으로 대신
    mindmap_model_dir: Path = BACKEND_DIR / "models" / "mindmap"

    # 음성·손글씨를 글로 바꾸는 로컬 모델 폴더 (scripts/fetch_extract_models.py로 받는다). 없는 종류는 화면에서 꺼진다
    extract_model_dir: Path = BACKEND_DIR / "models" / "extract"

    # 경로
    config_dir: Path = BACKEND_DIR / "config"
    prompts_dir: Path = BACKEND_DIR / "prompts"

    cors_origins: str = "http://localhost:5173"

    # 운영: 프론트 빌드 결과 폴더. 지정하면 /api 외 경로에서 앱 화면을 내준다 (Dockerfile 참고).
    static_dir: Path | None = None

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, v: str) -> str:
        # 호스팅 업체가 주는 postgres:// · postgresql:// 주소를 psycopg3 드라이버 주소로 바꾼다
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def invite_code_list(self) -> list[str]:
        return [c.strip() for c in self.invite_codes.split(",") if c.strip()]

    @property
    def cors_origin_list(self) -> list[str]:
        return [c.strip() for c in self.cors_origins.split(",") if c.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
