"""DB 테이블. 첫 사이클(Discover → Define 5Whys)에 필요한 6개 테이블만 정의한다.

나머지(evaluations, problem_definitions, solutions ...)는 해당 단계에 들어갈 때 추가한다.
모든 사용자 작성물은 원문을 그대로 남긴다.
"""
from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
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
    """메인에서 자유롭게 쓰는 불편함·아이디어 기록.

    사용자가 그중 하나를 골라 "키우기"를 시작하면(growing_since) 그 기록이 더블 다이아몬드의 주제가 된다.
    그 안에서 Discover 카드(ProblemCard.idea_id)를 발산하고, Define 묶음(Cluster.idea_id)으로 수렴한다.
    """

    __tablename__ = "ideas"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    raw_text: Mapped[str] = mapped_column(Text)
    input_type: Mapped[str] = mapped_column(String(10), default="text")  # text | voice
    growing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # 다른 주제를 키우다 "방금 떠오른 아이디어"로 적은 기록이면 그 주제와 단계
    origin_idea_id: Mapped[int | None] = mapped_column(ForeignKey("ideas.id"), nullable=True)
    origin_stage: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # 회의에서 나온 주제. 여기서 나온 글은 유료 AI(OpenAI)로만 보낸다 (services/questions.py)
    from_meeting: Mapped[bool] = mapped_column(Boolean, default=False)
    # 짧은 길(단계마다 추천에서 고르기)의 진행. None이면 질문에 답하는 긴 길만 쓴 주제다. 모양은 api/quick.py
    quick: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProblemCard(Base):
    """Discover 발산 단위. idea_id = 키우고 있는 기록(주제)."""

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
    # Discover 질문 갈래에 답하며 생긴 카드면 그 갈래 (assumption|who|context|workaround|verify)
    lens: Mapped[str | None] = mapped_column(String(20), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(Embedding, nullable=True)
    stage: Mapped[str] = mapped_column(String(20), default="discover")
    source: Mapped[str] = mapped_column(String(10), default="user")  # user | ai | memo (stage = 메모를 적은 단계)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Mission(Base):
    """Discover 현장 미션: 동료에게 묻기·검색하기·직접 관찰하기처럼 앱 밖에서 해야 하는 활동.

    문장은 고정 틀을 사용자가 고쳐 쓴다(AI 없음). 하고 나서 적은 결과는 Discover 카드(lens=verify)가 된다.
    """

    __tablename__ = "missions"

    id: Mapped[int] = mapped_column(primary_key=True)
    idea_id: Mapped[int] = mapped_column(ForeignKey("ideas.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # ask | search | observe | try(짧은 길에서 고른 먼저 해 볼 일)
    text: Mapped[str] = mapped_column(Text)
    question_log_id: Mapped[int | None] = mapped_column(Integer)  # 어떤 질문에서 나왔는지
    status: Mapped[str] = mapped_column(String(10), default="todo")  # todo | done | dropped
    result: Mapped[str | None] = mapped_column(Text)
    card_id: Mapped[int | None] = mapped_column(ForeignKey("problem_cards.id", ondelete="SET NULL"), nullable=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Cluster(Base):
    """Define에서 사용자가 직접 만든 묶음. 같은 주제(idea)의 Discover 카드만 담는다."""

    __tablename__ = "clusters"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    idea_id: Mapped[int | None] = mapped_column(ForeignKey("ideas.id"), index=True, nullable=True)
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


# ---------------- Define 나머지 ----------------

EVAL_CRITERIA = ("frequency", "severity", "alternative", "vision_fit", "evidence")
EVAL_CRITERIA_KO = {
    "frequency": "빈도",
    "severity": "심각도",
    "alternative": "대안 불만족",
    "vision_fit": "비전 적합성",
    "evidence": "근거 강도",
}


class Evaluation(Base):
    """묶음 평가: 사용자가 먼저 점수를 매기고, 그다음 AI 의견(점수·이유)을 받는다."""

    __tablename__ = "evaluations"

    id: Mapped[int] = mapped_column(primary_key=True)
    cluster_id: Mapped[int] = mapped_column(ForeignKey("clusters.id", ondelete="CASCADE"), index=True)
    criterion: Mapped[str] = mapped_column(String(20))  # EVAL_CRITERIA
    user_score: Mapped[int | None] = mapped_column(Integer)  # 1~5
    ai_score: Mapped[int | None] = mapped_column(Integer)
    ai_reason: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    __table_args__ = (UniqueConstraint("cluster_id", "criterion", name="uq_eval_cluster_criterion"),)


class ProblemDefinition(Base):
    """'[누구]는 [무엇]이 필요하다. 왜냐하면 [인사이트]' + HMW. 고칠 때마다 version을 올려 새 행으로 남긴다."""

    __tablename__ = "problem_definitions"

    id: Mapped[int] = mapped_column(primary_key=True)
    cluster_id: Mapped[int] = mapped_column(ForeignKey("clusters.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    who: Mapped[str] = mapped_column(Text)
    need: Mapped[str] = mapped_column(Text)
    insight: Mapped[str] = mapped_column(Text)
    hmw_text: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    # user | ai(초안 그대로) | edited | mindmap(첫 번째 다이아를 건너뛰고 마인드맵에서 바로 옴) | quick(짧은 길에서 고름)
    source: Mapped[str] = mapped_column(String(10), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------------- Develop ----------------


class Solution(Base):
    """Develop 해결책. SCAMPER 카드에서 나온 것이면 scamper_type을 남긴다."""

    __tablename__ = "solutions"

    id: Mapped[int] = mapped_column(primary_key=True)
    definition_id: Mapped[int] = mapped_column(ForeignKey("problem_definitions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    scamper_type: Mapped[str | None] = mapped_column(String(20))
    question_log_id: Mapped[int | None] = mapped_column(Integer)  # 어떤 SCAMPER 질문에서 나왔는지
    embedding: Mapped[list[float] | None] = mapped_column(Embedding, nullable=True)
    group_id: Mapped[int | None] = mapped_column(Integer)  # 중복 해결책 정리 결과 (같은 값 = 비슷한 해결책)
    source: Mapped[str] = mapped_column(String(10), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------------- Deliver ----------------


class SolutionScore(Base):
    """NUF(새로움·유용함·실현 가능성, 1~5)와 가정 체크리스트."""

    __tablename__ = "solution_scores"

    solution_id: Mapped[int] = mapped_column(ForeignKey("solutions.id", ondelete="CASCADE"), primary_key=True)
    new: Mapped[int | None] = mapped_column(Integer)
    useful: Mapped[int | None] = mapped_column(Integer)
    feasible: Mapped[int | None] = mapped_column(Integer)
    # [{"text": "...", "checked": false, "source": "ai"|"user"}]
    assumptions: Mapped[list | None] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SolutionTest(Base):
    """Deliver의 가장 작은 테스트: 가설·할 일(시제품)·성공 기준·실패하면 돌아갈 단계 → 며칠 뒤 결과·배운 것·판단.

    AI는 쓰지 않는다. 모든 칸은 사용자가 쓴다.
    """

    __tablename__ = "solution_tests"

    id: Mapped[int] = mapped_column(primary_key=True)
    solution_id: Mapped[int] = mapped_column(ForeignKey("solutions.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    hypothesis: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)  # 무엇을 보여 주거나 해 줄지 (시제품)
    audience: Mapped[str | None] = mapped_column(Text)  # 누구에게, 몇 명 (성공 기준의 분모)
    success_criterion: Mapped[str] = mapped_column(Text)
    on_fail: Mapped[str] = mapped_column(String(10))  # discover | define | develop
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)  # 결과를 물어볼 날
    result: Mapped[str | None] = mapped_column(Text)
    learned: Mapped[str | None] = mapped_column(Text)
    met: Mapped[str | None] = mapped_column(String(10))  # yes | no | unclear (사용자가 기준과 비교해 고른다)
    quote: Mapped[str | None] = mapped_column(Text)  # 기억에 남는 반응·말 한마디 (그대로)
    decision: Mapped[str | None] = mapped_column(String(10))  # keep | modify | drop
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OneLineCard(Base):
    """최종 한 문장 카드. 형식이 잠정이라 style은 JSON으로 열어 둔다."""

    __tablename__ = "one_line_cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    definition_id: Mapped[int] = mapped_column(ForeignKey("problem_definitions.id", ondelete="CASCADE"), index=True)
    sentence: Mapped[str] = mapped_column(Text)
    solution_ids: Mapped[list] = mapped_column(JSON, default=list)
    style: Mapped[dict | None] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(Integer, default=1)
    source: Mapped[str] = mapped_column(String(10), default="user")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------------- 정보 피드 ----------------


class FeedItem(Base):
    """'문제 → 해결책' 사례. problem 문장을 임베딩해 사용자 문제와 매칭한다."""

    __tablename__ = "feed_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(120), unique=True)
    problem: Mapped[str] = mapped_column(Text)
    solution: Mapped[str] = mapped_column(Text)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    source_url: Mapped[str | None] = mapped_column(Text)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)  # 목업 예시 사례
    embedding: Mapped[list[float] | None] = mapped_column(Embedding, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FeedReaction(Base):
    """사례를 보여 줬는지(shown), 눌렀는지(open), 도움이 됐는지(helpful/not_helpful). 어떤 사례를 더 모을지 정하는 데 쓴다."""

    __tablename__ = "feed_reactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    feed_item_id: Mapped[int] = mapped_column(ForeignKey("feed_items.id", ondelete="CASCADE"), index=True)
    context_type: Mapped[str | None] = mapped_column(String(20))  # definition | browse
    context_id: Mapped[int | None] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(15))  # shown | open | helpful | not_helpful
    similarity: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RewardLog(Base):
    """리워드 적립·사용 기록. 잔액 = delta 합. (베타: 아이디어 기록으로 적립, AI 이야기 정리에 사용)"""

    __tablename__ = "reward_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    delta: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(20))  # idea | new_area | story
    ref_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------------- 마인드맵 (더블 다이아몬드 앞의 1차 발산) ----------------


class Mindmap(Base):
    """생각을 펼치는 지도. 사용자가 직접 만들거나, 글(다른 AI와의 대화 등)에서 자동으로 만든다. 중심 주제 = 뿌리 가지."""

    __tablename__ = "mindmaps"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    origin: Mapped[str] = mapped_column(String(10), default="user")  # user | file
    file_name: Mapped[str | None] = mapped_column(String(200))
    from_meeting: Mapped[bool] = mapped_column(Boolean, default=False)  # 회의 글로 만든 맵
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    nodes: Mapped[list["MindmapNode"]] = relationship(
        back_populates="mindmap", cascade="all, delete-orphan", order_by="MindmapNode.position, MindmapNode.id"
    )
    edits: Mapped[list["MindmapEdit"]] = relationship(cascade="all, delete-orphan", order_by="MindmapEdit.id")


class MindmapNode(Base):
    """가지 하나. 원본 파일은 저장하지 않고, 가지마다 근거가 된 원문만 note에 남긴다."""

    __tablename__ = "mindmap_nodes"
    # 위 가지를 지우면 DB가 아래 가지를 먼저 지우므로 지운 줄 수를 세지 않는다
    __mapper_args__ = {"confirm_deleted_rows": False}

    id: Mapped[int] = mapped_column(primary_key=True)
    mindmap_id: Mapped[int] = mapped_column(ForeignKey("mindmaps.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("mindmap_nodes.id", ondelete="CASCADE"), index=True, nullable=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0)
    text: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    # 세부 내용. core가 None이면 아직 정리하지 않은 것이라 note에서 골라 보여 준다. points: 세부 아이디어 글 목록
    core: Mapped[str | None] = mapped_column(Text)
    points: Mapped[list | None] = mapped_column(JSON)
    # user(앱에서 직접 씀) | me(대화에서 내가 한 말) | ai(대화에서 AI가 한 말) | file(그 밖의 글)
    source: Mapped[str] = mapped_column(String(10), default="user")
    # 이 가지에서 시작한 주제, 이 가지에서 가져간 발견 카드
    idea_id: Mapped[int | None] = mapped_column(ForeignKey("ideas.id", ondelete="SET NULL"), index=True, nullable=True)
    card_id: Mapped[int | None] = mapped_column(ForeignKey("problem_cards.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    mindmap: Mapped[Mindmap] = relationship(back_populates="nodes")


class MindmapEdit(Base):
    """되돌리기 한 번에 필요한 것: 바꾸기 전 가지들의 모습. 맵마다 최근 몇 번만 둔다."""

    __tablename__ = "mindmap_edits"

    id: Mapped[int] = mapped_column(primary_key=True)
    mindmap_id: Mapped[int] = mapped_column(ForeignKey("mindmaps.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))  # add | edit | move | delete
    # add면 [{"id"}], edit·move면 바꾸기 전 가지 하나, delete면 지운 가지 전부(위 가지가 먼저)
    nodes: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ---------------- 회의 (녹음·녹취록 → 결론 확인 → 가정 → 더블 다이아몬드 → 할 일) ----------------


class Meeting(Base):
    """회의 하나. 녹음과 전체 글은 저장하지 않고, 항목마다 근거가 된 말과 마인드맵만 남긴다."""

    __tablename__ = "meetings"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    held_on: Mapped[date] = mapped_column(Date)
    people: Mapped[list] = mapped_column(JSON, default=list)  # 참석자 이름
    mindmap_id: Mapped[int | None] = mapped_column(ForeignKey("mindmaps.id", ondelete="SET NULL"), nullable=True)
    prev_id: Mapped[int | None] = mapped_column(ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True)  # 이어지는 지난 회의
    state: Mapped[str] = mapped_column(String(10), default="ready")  # reading(읽는 중) | ready | failed(AI가 읽지 못함)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    items: Mapped[list["MeetingItem"]] = relationship(cascade="all, delete-orphan", order_by="MeetingItem.id")
    todos: Mapped[list["Todo"]] = relationship(cascade="all, delete-orphan", order_by="Todo.id")


class MeetingItem(Base):
    """회의에서 뽑은 것 하나. AI는 후보만 내고, 확정(status)은 사용자가 한다."""

    __tablename__ = "meeting_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))  # decided | open | assumption | todo | idea
    text: Mapped[str] = mapped_column(Text)
    quote: Mapped[str | None] = mapped_column(Text)  # 회의에서 실제로 한 말
    who: Mapped[str | None] = mapped_column(String(40))  # 할 일일 때: 회의에서 말한 담당자
    due_on: Mapped[date | None] = mapped_column(Date)
    # new(아직 안 봄) | ok(맞아요) | dropped(빼기) | checked(가정: 이미 확인함) | skipped(넘어가기·나중에)
    # | todo(할 일로 남김) | growing(더블 다이아몬드로 보냄)
    # 다음 회의에서 다룬 못 정한 것: settled(정해짐) | carried(또 못 정해서 넘김) | closed(필요 없어짐)
    status: Mapped[str] = mapped_column(String(10), default="new")
    source: Mapped[str] = mapped_column(String(10), default="user")  # ai | user(직접 쓰거나 고침) | carry(지난 회의에서 넘어옴)
    idea_id: Mapped[int | None] = mapped_column(ForeignKey("ideas.id", ondelete="SET NULL"), nullable=True)
    asked: Mapped[str | None] = mapped_column(Text)  # 정한 것이면, 정하기 전에 못 정한 것으로 적혀 있던 글
    options: Mapped[list] = mapped_column(JSON, default=list)  # 못 정한 것에 AI가 낸 추천 [{kind, text, why}]
    # 못 정한 것의 상황 {way, second, why, next, choices} (services/meeting.py WAYS). 판단한 적이 없으면 null
    route: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # 안건을 펼친 공간 {유형: {notes, line}} (services/meeting.py SIDES)
    board: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # 지난 회의의 못 정한 것에 답한 항목이면 그 항목
    from_item_id: Mapped[int | None] = mapped_column(ForeignKey("meeting_items.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Todo(Base):
    """다음까지 할 일."""

    __tablename__ = "todos"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("meeting_items.id", ondelete="SET NULL"), nullable=True)
    text: Mapped[str] = mapped_column(Text)
    who: Mapped[str | None] = mapped_column(String(40))
    due_on: Mapped[date | None] = mapped_column(Date)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
