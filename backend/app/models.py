"""DB 테이블. 첫 사이클(Discover → Define 5Whys)에 필요한 6개 테이블만 정의한다.

나머지(evaluations, problem_definitions, solutions ...)는 해당 단계에 들어갈 때 추가한다.
모든 사용자 작성물은 원문을 그대로 남긴다.
"""
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.core.db import Base

EMBEDDING_DIM = 384  # multilingual-e5-small


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Embedding(TypeDecorator):
    """PostgreSQL에서는 pgvector vector(384), 그 외(sqlite 테스트)에서는 JSON 배열."""

    impl = JSON
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import Vector

            return dialect.type_descriptor(Vector(EMBEDDING_DIM))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return [float(v) for v in value]

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return [float(v) for v in value]


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    nickname: Mapped[str] = mapped_column(String(40))
    university: Mapped[str | None] = mapped_column(String(80))
    invite_code: Mapped[str | None] = mapped_column(String(40))
    consent_ai_transfer: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_training: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (UniqueConstraint("nickname", "invite_code", name="uq_user_nickname_invite"),)


class Idea(Base):
    """앱을 열자마자 쓰는 원문 기록 (정리 전)."""

    __tablename__ = "ideas"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    raw_text: Mapped[str] = mapped_column(Text)
    input_type: Mapped[str] = mapped_column(String(10), default="text")  # text | voice
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProblemCard(Base):
    """Discover 발산 단위."""

    __tablename__ = "problem_cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    idea_id: Mapped[int | None] = mapped_column(ForeignKey("ideas.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    # None = 아직 판별 안 함, True = 해결책형, False = 불편함형
    is_solution_form: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # 해결책형을 불편함으로 되돌렸을 때 원래 문장
    reverted_from: Mapped[str | None] = mapped_column(Text)
    persona: Mapped[str | None] = mapped_column(String(80))
    embedding: Mapped[list[float] | None] = mapped_column(Embedding, nullable=True)
    stage: Mapped[str] = mapped_column(String(20), default="discover")
    source: Mapped[str] = mapped_column(String(10), default="user")  # user | ai
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Cluster(Base):
    """Define에서 사용자가 직접 만든 묶음."""

    __tablename__ = "clusters"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    statement: Mapped[str | None] = mapped_column(Text)  # 묶음 한 문장
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    members: Mapped[list["ClusterMember"]] = relationship(
        back_populates="cluster", cascade="all, delete-orphan"
    )


class ClusterMember(Base):
    __tablename__ = "cluster_members"

    cluster_id: Mapped[int] = mapped_column(ForeignKey("clusters.id"), primary_key=True)
    problem_card_id: Mapped[int] = mapped_column(ForeignKey("problem_cards.id"), primary_key=True)
    added_by: Mapped[str] = mapped_column(String(10), default="user")  # user | hint
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    cluster: Mapped[Cluster] = relationship(back_populates="members")
    card: Mapped[ProblemCard] = relationship()


class QuestionLog(Base):
    """AI 질문과 사용자 반응 전부. 향후 파인튜닝 데이터."""

    __tablename__ = "question_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)

    stage: Mapped[str] = mapped_column(String(20))  # discover/define/develop/deliver
    question_type: Mapped[str] = mapped_column(String(30))  # concrete/revert/solution_detect/5whys ...
    target_type: Mapped[str] = mapped_column(String(20))  # card/cluster/definition/solution
    target_id: Mapped[int] = mapped_column(Integer)

    context_summary: Mapped[str] = mapped_column(Text)  # 범용 AI에 실제로 보낸 요약 입력
    prompt_id: Mapped[str] = mapped_column(String(40))
    prompt_version: Mapped[int] = mapped_column(Integer)

    model_provider: Mapped[str] = mapped_column(String(20))  # gemini/openai/light/fixed/fake
    model_name: Mapped[str] = mapped_column(String(60))
    route_reason: Mapped[str] = mapped_column(Text)

    question_text: Mapped[str] = mapped_column(Text)
    reason_text: Mapped[str | None] = mapped_column(Text)
    raw_output: Mapped[dict | None] = mapped_column(JSON)  # 모델이 준 JSON 전체 (suggestion, label 등)

    answer_text: Mapped[str | None] = mapped_column(Text)
    answer_length: Mapped[int | None] = mapped_column(Integer)
    answer_latency_sec: Mapped[float | None] = mapped_column(Float)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    feedback: Mapped[str | None] = mapped_column(String(10))  # like/dislike/skip

    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    cost_estimate: Mapped[float] = mapped_column(Float, default=0.0)  # USD
