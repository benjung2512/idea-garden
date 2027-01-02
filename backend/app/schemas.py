from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginIn(BaseModel):
    invite_code: str
    nickname: str = Field(min_length=1, max_length=40)
    university: str | None = None
    consent_ai_transfer: bool  # 입력 내용이 외부 AI 제공사로 전송됨에 동의 (필수)
    consent_training: bool = False  # 질문 로그 학습 활용 동의 (필수/선택 미정 → 우선 선택)


class LoginOut(BaseModel):
    token: str
    user_id: int
    nickname: str


StageKey = Literal["discover", "define", "develop", "deliver"]


class IdeaIn(BaseModel):
    raw_text: str = Field(min_length=1, max_length=2000)
    input_type: Literal["text", "voice"] = "text"
    # 다른 주제를 키우다 떠오른 아이디어면 그 주제와 단계
    origin_idea_id: int | None = None
    origin_stage: StageKey | None = None


class IdeaPatch(BaseModel):
    raw_text: str = Field(min_length=1, max_length=2000)


class IdeaOut(BaseModel):
    """메인 기록 하나. growing_since가 있으면 키우는 중."""

    id: int
    raw_text: str
    growing_since: datetime | None
    card_count: int
    cluster_count: int
    definition_count: int
    origin_idea_id: int | None = None
    origin_stage: str | None = None
    origin_text: str | None = None  # 떠오른 곳(주제)의 원문
    map_id: int | None = None  # 이 기록을 중심에 둔 마인드맵
    map_branches: int = 0  # 그 맵의 가지 수 (중심 주제는 빼고)
    quick: bool = False  # 짧은 길로 키우는 주제
    from_item: int | None = None  # 문제가 흐린 회의 안건에서 왔으면 그 안건. 문제를 정하면 거기로 돌아간다
    created_at: datetime


LensKey = Literal["assumption", "who", "context", "workaround", "verify"]


class ProblemCardIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    lens: LensKey | None = None
    question_log_id: int | None = None  # 이 카드가 답한 Discover 질문


class MemoIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    stage: Literal["discover", "define", "develop", "deliver"]  # 어느 단계에서 떠올랐는지

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("메모가 비어 있어요")
        return v.strip()


class DiscoverAskIn(BaseModel):
    lens: LensKey | None = None  # 비우면 가장 덜 물어본 갈래


class UnstickIn(BaseModel):
    """풀 문제를 쓰다 막힌 칸과 지금까지 적은 것."""

    field: Literal["who", "need", "insight", "hmw_text"]
    who: str = Field(default="", max_length=500)
    need: str = Field(default="", max_length=500)
    insight: str = Field(default="", max_length=500)


class CardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    idea_id: int | None
    text: str
    is_solution_form: bool | None
    reverted_from: str | None
    lens: str | None = None
    source: str  # user | ai | memo (단계를 하다 자유롭게 적은 생각 메모)
    stage: str = "discover"  # 메모면 적은 단계
    created_at: datetime
    # 이번에 적은 카드가 평소 내 생각과 다른 영역이라 리워드를 받았으면 그 양 (POST /ideas/{id}/cards에서만)
    new_area_reward: int = 0


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    stage: str
    question_type: str
    target_type: str
    target_id: int
    question_text: str
    reason_text: str | None
    raw_output: dict | None
    model_provider: str
    answer_text: str | None
    feedback: str | None
    created_at: datetime


class AnswerIn(BaseModel):
    answer_text: str = Field(min_length=1, max_length=2000)


class FeedbackIn(BaseModel):
    feedback: Literal["like", "dislike", "skip"]


class RevertIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class ClusterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    statement: str | None = None


class ClusterPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    statement: str | None = None


class MemberIn(BaseModel):
    card_id: int
    added_by: Literal["user", "hint"] = "user"


class ClusterOut(BaseModel):
    id: int
    idea_id: int | None
    name: str
    statement: str | None
    card_ids: list[int]
    created_at: datetime


class HintOut(BaseModel):
    card: CardOut
    similarity: float


class FiveWhysOut(BaseModel):
    done: bool
    depth: int  # 지금까지 답한 "왜"의 수
    question: QuestionOut | None
    history: list[QuestionOut]


class WhysCheckIn(BaseModel):
    answer_text: str = Field(max_length=2000)


class WhysSignalOut(BaseModel):
    kind: Literal["stuck", "bedrock"]
    reason: Literal["unknown", "short", "repeat", "nature", "society"]
    candidate: str | None = None  # bedrock: 바로 윗단계 답 (원인 후보)
    similar_to: str | None = None  # repeat: 겹치는 앞 답


class WhysCheckOut(BaseModel):
    signal: WhysSignalOut | None


# ---------------- Define 나머지 ----------------


class LinkIn(BaseModel):
    cluster_ids: list[int] = Field(min_length=2, max_length=6)


class EvalRow(BaseModel):
    criterion: str
    label: str
    user_score: int | None
    ai_score: int | None
    ai_reason: str | None


class EvalIn(BaseModel):
    scores: dict[str, int]  # criterion → 1~5


class DefinitionDraft(BaseModel):
    who: str
    need: str
    insight: str
    hmw_text: str
    draft_log_id: int | None = None  # AI 초안에서 출발했으면 그 질문 로그 id


class DefinitionIn(BaseModel):
    who: str = Field(min_length=1)
    need: str = Field(min_length=1)
    insight: str = Field(min_length=1)
    hmw_text: str = Field(min_length=1)
    draft_log_id: int | None = None


class DefinitionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cluster_id: int
    who: str
    need: str
    insight: str
    hmw_text: str
    version: int
    source: str
    created_at: datetime


class DefinitionState(BaseModel):
    latest: DefinitionOut | None
    versions: list[DefinitionOut]


# ---------------- Develop ----------------

ScamperType = Literal["substitute", "combine", "adapt", "modify", "put_to_other_use", "eliminate", "reverse"]
# 구체화 카드(고정 질문, AI 없음): 실제 이름으로 · 어려운 가정을 없애 줄 파트너 · 전달 경로
ConcreteType = Literal["concrete_name", "concrete_partner", "concrete_channel"]


class SolutionIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    scamper_type: ScamperType | ConcreteType | None = None
    question_log_id: int | None = None  # SCAMPER 카드에 답하며 쓴 해결책이면 그 카드 id


class SolutionPatch(BaseModel):
    text: str = Field(min_length=1, max_length=1000)


class SolutionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    definition_id: int
    text: str
    scamper_type: str | None
    question_log_id: int | None
    group_id: int | None
    source: str
    created_at: datetime


class ScamperIn(BaseModel):
    count: int = Field(default=4, ge=1, le=7)


class SolutionGroup(BaseModel):
    group_id: int
    solutions: list[SolutionOut]


# ---------------- Deliver ----------------


class Assumption(BaseModel):
    text: str
    checked: bool = False
    source: Literal["ai", "user"] = "user"


class ScoreIn(BaseModel):
    new: int | None = Field(default=None, ge=1, le=5)
    useful: int | None = Field(default=None, ge=1, le=5)
    feasible: int | None = Field(default=None, ge=1, le=5)
    assumptions: list[Assumption] | None = None


class ScoreOut(BaseModel):
    solution_id: int
    new: int | None
    useful: int | None
    feasible: int | None
    total: int | None
    assumptions: list[Assumption]


class CardDraft(BaseModel):
    sentence: str
    reason: str | None
    draft_log_id: int | None


class CardIn(BaseModel):
    sentence: str = Field(min_length=1, max_length=200)
    solution_ids: list[int] = Field(default_factory=list)
    style: dict | None = None
    draft_log_id: int | None = None


class CardOutFinal(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    definition_id: int
    sentence: str
    solution_ids: list[int]
    style: dict | None
    version: int
    source: str
    created_at: datetime


# ---------------- 정보 피드 ----------------


class FeedItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    problem: str
    solution: str
    tags: list[str]
    source_url: str | None
    is_mock: bool


class FeedMatch(BaseModel):
    item: FeedItemOut
    similarity: float


class FeedReactionIn(BaseModel):
    action: Literal["open", "helpful", "not_helpful"]
    context_type: Literal["definition", "browse"] | None = None
    context_id: int | None = None


# ---------------- Deliver: 가장 작은 테스트 ----------------

FailStage = Literal["discover", "define", "develop"]


class TestIn(BaseModel):
    __test__ = False  # pytest가 테스트 클래스로 모으지 않게

    hypothesis: str = Field(min_length=1, max_length=1000)
    action: str = Field(min_length=1, max_length=1000)
    audience: str | None = Field(default=None, max_length=500)
    success_criterion: str = Field(min_length=1, max_length=500)
    on_fail: FailStage
    check_after_days: int = Field(default=7, ge=0, le=60)


class TestPatch(BaseModel):
    __test__ = False

    hypothesis: str | None = Field(default=None, min_length=1, max_length=1000)
    action: str | None = Field(default=None, min_length=1, max_length=1000)
    audience: str | None = Field(default=None, max_length=500)
    success_criterion: str | None = Field(default=None, min_length=1, max_length=500)
    on_fail: FailStage | None = None
    result: str | None = Field(default=None, max_length=2000)
    learned: str | None = Field(default=None, max_length=2000)
    quote: str | None = Field(default=None, max_length=2000)
    met: Literal["yes", "no", "unclear"] | None = None
    decision: Literal["keep", "modify", "drop"] | None = None


class TestOut(BaseModel):
    __test__ = False
    model_config = ConfigDict(from_attributes=True)

    id: int
    solution_id: int
    hypothesis: str
    action: str
    audience: str | None = None
    success_criterion: str
    on_fail: str
    due_at: datetime
    result: str | None
    learned: str | None
    met: str | None = None
    quote: str | None = None
    decision: str | None
    decided_at: datetime | None
    created_at: datetime


class DueTestOut(BaseModel):
    """결과를 물어볼 때가 된 테스트 (메인에서 "테스트 해 보셨어요?")."""

    test: TestOut
    solution_text: str
    definition_id: int
    idea_id: int | None
    idea_text: str | None


# ---------------- Discover: 현장 미션 ----------------

MissionKind = Literal["ask", "search", "observe"]


class MissionIn(BaseModel):
    kind: MissionKind
    text: str = Field(min_length=1, max_length=1000)
    question_log_id: int | None = None


class MissionPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=1000)
    status: Literal["todo", "done", "dropped"] | None = None
    result: str | None = Field(default=None, max_length=2000)


class MissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    idea_id: int
    kind: str
    text: str
    question_log_id: int | None
    status: str
    result: str | None
    card_id: int | None
    done_at: datetime | None
    created_at: datetime


class OpenMissionOut(BaseModel):
    mission: MissionOut
    idea_text: str


# ---------------- 마인드맵 ----------------

MINDMAP_TEXT_MAX = 100_000  # 자동 생성에 넣을 수 있는 글자 수
NODE_TEXT_MAX = 200


class MindmapIn(BaseModel):
    """직접 만들기. 메인 기록에서 시작하면 idea_id만, 새로 시작하면 중심 주제(text)."""

    text: str | None = Field(default=None, min_length=1, max_length=NODE_TEXT_MAX)
    idea_id: int | None = None


class ExtractOptions(BaseModel):
    """이 서버에서 읽을 수 있는 종류 (글·문서는 늘 된다)."""

    audio: bool
    handwriting: bool


class ExtractOut(BaseModel):
    id: str
    kind: Literal["text", "document", "audio", "handwriting"]
    file_name: str
    status: Literal["waiting", "running", "done", "failed"]
    progress: float = 0.0
    text: str | None = None
    unsure: list[str] = []  # 손글씨에서 확실하지 않은 줄
    note: str | None = None
    error: str | None = None


class MapFocus(BaseModel):
    label: str = Field(min_length=1, max_length=NODE_TEXT_MAX)
    about: str | None = None  # 이 중점에 드는 큰 가지들
    ids: list[str] = Field(max_length=20)


class MindmapFileIn(BaseModel):
    text: str = Field(min_length=1, max_length=MINDMAP_TEXT_MAX)
    file_name: str | None = Field(default=None, max_length=200)
    spoken: bool = False  # 녹음을 옮긴 글인가. 잘못 들은 낱말을 AI가 고쳐 이름 지을 수 있게 한다
    use_ai: bool = False  # 가지마다 줄인 문장 몇 개를 범용 AI에 보내 핵심 키워드를 받는다
    focuses: list[MapFocus] = Field(default=[], max_length=10)  # /mindmaps/focuses가 준 중점들. 맵의 큰 가지가 된다
    focus: str | None = Field(default=None, max_length=NODE_TEXT_MAX)  # 그 가운데 사용자가 고른 것의 이름


class MapFocusesOut(BaseModel):
    focuses: list[MapFocus]


class NodeIn(BaseModel):
    parent_id: int
    text: str = Field(min_length=1, max_length=NODE_TEXT_MAX)


class NodePatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=NODE_TEXT_MAX)
    parent_id: int | None = None  # 다른 가지 아래로 옮기기


class NodeDetail(BaseModel):
    """마지막 위계의 가지를 눌렀을 때 보여 줄 것."""

    core: str | None
    points: list[str]
    quote: str | None  # 바탕이 된 원문 한 마디


class NodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    parent_id: int | None
    text: str
    note: str | None
    detail: NodeDetail | None = None
    source: str
    idea_id: int | None
    card_id: int | None


class MindmapSummary(BaseModel):
    id: int
    title: str
    origin: str
    node_count: int
    created_at: datetime


class MindmapOut(MindmapSummary):
    file_name: str | None
    nodes: list[NodeOut]
    undo: Literal["add", "edit", "move", "delete"] | None = None  # 되돌리기를 누르면 취소될 일. 없으면 되돌릴 것이 없다
    details_todo: bool = False  # AI가 아직 세부 내용을 정리하지 않은 가지가 있다 → POST /mindmaps/{id}/details
    notice: str | None = None  # 글로 만들 때 한 번: AI가 키워드를 못 붙였을 때의 안내


class MindmapStartIn(BaseModel):
    """마인드맵에서 더블 다이아몬드로. to=develop이면 첫 번째 다이아(발견·정의)를 건너뛴다."""

    node_id: int  # 주제가 될 가지
    keep_ids: list[int] = Field(default_factory=list, max_length=100)  # 카드로 가져갈 가지
    to: Literal["discover", "develop"] = "discover"
    hmw_text: str | None = Field(default=None, max_length=500)  # develop일 때 필수: 어떤 문제를 풀지
    who: str | None = Field(default=None, max_length=200)


class MapProblemsIn(BaseModel):
    node_id: int  # 주제가 될 가지
    keep_ids: list[int] = Field(default_factory=list, max_length=100)
    use_ai: bool = False  # 외부 AI 없이 만든 맵이어도 이번 한 번은 보내기로 했나


class MapProblem(BaseModel):
    hmw: str
    who: str | None = None


class MapProblemsOut(BaseModel):
    about: str | None = None  # 고른 생각이 어떤 내용인지 한두 문장
    problems: list[MapProblem]  # 쓸 만한 것이 없으면 빈 목록
    needs_ok: bool = False  # 외부 AI 없이 만든 맵이라 보내지 않았다. 사용자가 원하면 use_ai로 다시 부른다


class IdeaMapOut(BaseModel):
    """이 주제가 시작된 마인드맵. 가지의 card_id가 있으면 이미 카드로 가져온 것이다."""

    map: MindmapOut
    node_id: int  # 주제가 된 가지
    locked: list[int]  # 카드를 따로 고치거나 묶음에 넣어서 맵으로 되돌리지 않는 가지


class MapReturnIn(BaseModel):
    node_ids: list[int] = Field(min_length=1, max_length=300)


class MindmapStartOut(BaseModel):
    idea: IdeaOut
    definition_id: int | None = None


# ---------------- 회의 ----------------

ItemKind = Literal["decided", "open", "assumption", "todo", "idea"]
ItemStatus = Literal["new", "ok", "dropped", "checked", "skipped", "todo"]
Person = Annotated[str, Field(min_length=1, max_length=40)]


class AiBudget(BaseModel):
    """충전한 OpenAI 금액을 얼마나 썼나. 앱이 기록한 사용량으로 계산한 값이다."""

    spent_usd: float
    credit_usd: float
    level: Literal["ok", "near", "out"]


class MeetingOptions(BaseModel):
    available: bool  # 이 서버에서 회의를 다룰 수 있나
    ai: bool  # 회의 내용을 읽을 AI가 켜져 있나
    budget: AiBudget


class MeetingIn(BaseModel):
    text: str = Field(min_length=1, max_length=MINDMAP_TEXT_MAX)
    title: str | None = Field(default=None, max_length=200)
    held_on: date
    people: list[Person] = Field(default=[], max_length=30)
    told: bool  # 참석자에게 녹음·정리를 알렸다고 확인했나
    spoken: bool = False
    use_ai: bool = True  # 끄면 외부로 보내지 않고 항목을 직접 적는다
    prev_id: int | None = None  # 이어지는 지난 회의


class MeetingItemIn(BaseModel):
    kind: ItemKind
    text: str = Field(min_length=1, max_length=500)


ItemWay = Literal["problem", "ideas", "choose", "think", "info", "talk"]
BoardWay = Literal["ideas", "choose", "think", "info", "talk"]  # 문제가 흐린 안건은 공간 대신 더블 다이아몬드의 발견 질문으로 간다


class ItemRoute(BaseModel):
    """못 정한 것의 상황. 이 값대로 맞는 화면을 바로 연다."""

    way: ItemWay
    second: ItemWay | Literal[""] = ""  # way가 아니라고 하면 바꿀 상황
    why: str = ""
    next: str = ""  # ideas면 풀 문제 한 문장, info면 남길 할 일
    choices: list[str] = []  # choose면 회의에서 나온 선택지


class BoardNote(BaseModel):
    """안건을 펼치며 적은 것 하나."""

    id: int
    text: str = Field(min_length=1, max_length=300)
    card: str = Field(default="", max_length=40)  # 어느 카드를 보고 적었나
    source: Literal["user", "ai"] = "user"  # ai: 카드의 예를 그대로 담은 것


class BoardIn(BaseModel):
    notes: list[BoardNote] = Field(max_length=80)


class Card(BaseModel):
    """한 장씩 넘겨 보는 카드 (services/decks.py)."""

    name: str
    ask: str
    example: str = ""  # 눌러서 담을 수 있는 예
    fixed: bool = False  # 안건에 맞추지 못해 정해 둔 질문 그대로인가


class BoardOut(BaseModel):
    centre: str
    choices: list[str] = []  # 회의에서 나온 답. 고르는 안건에만
    notes: list[BoardNote]
    line: str = ""  # 전에 남긴 한 줄
    cards: list[Card]
    deck: int  # 이 묶음의 카드 수. cards는 그만큼 찰 때까지 쌓인다
    auto: bool  # 누르지 않아도 AI에게 도움을 받아도 되나


class LineOut(BaseModel):
    line: str


class LineIn(BaseModel):
    line: str = Field(min_length=1, max_length=500)


class MeetingItemPatch(BaseModel):
    way: ItemWay | None = None  # 사용자가 "다른 방법으로"를 눌렀을 때
    kind: ItemKind | None = None
    text: str | None = Field(default=None, min_length=1, max_length=500)
    status: ItemStatus | None = None


class ItemOption(BaseModel):
    kind: Literal["decide", "do"]  # 정한 것으로 / 정하기 전에 할 일로
    text: str
    why: str


class MeetingItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: ItemKind
    text: str
    quote: str | None
    who: str | None
    due_on: date | None
    status: str
    source: str
    idea_id: int | None
    from_item_id: int | None
    asked: str | None
    options: list[ItemOption]
    route: ItemRoute | None
    line: str = ""  # 알아낸 것이나 다음 회의에서 할 말


class TodoIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    who: str | None = Field(default=None, max_length=40)
    due_on: date | None = None
    item_id: int | None = None  # 이 항목에서 나온 할 일


class TodoPatch(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=500)
    who: str | None = Field(default=None, max_length=40)
    due_on: date | None = None
    done: bool | None = None


class TodoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    meeting_id: int
    item_id: int | None
    text: str
    who: str | None
    due_on: date | None
    done_at: datetime | None


class OpenTodoOut(BaseModel):
    todo: TodoOut
    meeting_title: str


class MeetingSummary(BaseModel):
    id: int
    title: str
    held_on: date
    decided: int
    open: int
    todos_left: int
    state: Literal["reading", "ready", "failed"]


class LeftItemOut(BaseModel):
    """지난 회의에서 못 정한 것."""

    item: MeetingItemOut
    meeting_title: str


class AnsweredOut(BaseModel):
    """지난 회의에서 못 정한 것 하나를 이번 회의에서 어떻게 했나."""

    item_id: int  # 이번 회의의 항목
    was: str
    result: Literal["decided", "open", "closed"]
    text: str


class LeftoversOut(BaseModel):
    """지난 회의에서 남은 것. 바로 앞 회의뿐 아니라 이어진 앞 회의 전부에서 모은다."""

    title: str  # 바로 앞 회의
    held_on: date
    opens: list[LeftItemOut]
    todos: list[OpenTodoOut]
    answered: list[AnsweredOut] = []


class CarryIn(BaseModel):
    """지난 회의의 못 정한 것에 답하기: 정했다 / 아직이다 / 이제 필요 없다."""

    item_id: int
    to: Literal["decided", "open", "closed"]
    text: str | None = Field(default=None, max_length=500)  # 정한 내용
    match_id: int | None = None  # 이번 회의에서 이미 뽑힌 결정이 그 답일 때


class MeetingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    held_on: date
    people: list[str]
    state: Literal["reading", "ready", "failed"]
    prev_id: int | None
    mindmap_id: int | None
    items: list[MeetingItemOut]
    todos: list[TodoOut]
    unread: list[int] = []  # 아직 상황을 판단하지 않은 못 정한 것. 회의를 열 때 한 번에 판단한다
    before: LeftoversOut | None = None  # 이어지는 지난 회의가 있을 때


class ItemStartIn(BaseModel):
    """못 정한 것을 더블 다이아몬드로. develop이면 어떤 문제를 풀지 한 문장이 필요하다."""

    to: Literal["discover", "develop"]
    hmw_text: str | None = Field(default=None, max_length=500)


# ---------------- 짧은 길 ----------------
QuickStep = Literal["pain", "problem", "ideas", "solution", "next"]  # next: 결론 뒤에 원할 때만 하는 작은 시험
QuickGather = Literal["pain", "ideas"]  # 여러 개를 마인드맵에 모으는 단계


class QuickOption(BaseModel):
    text: str
    why: str = ""
    angle: str = ""  # 모으는 단계: 어느 방향의 생각인가


class QuickPick(BaseModel):
    text: str
    why: str = ""
    stale: bool = False  # 앞 단계를 바꿔서 그대로 둘지 다시 봐야 한다


class QuickStepOut(BaseModel):
    key: QuickStep
    used: bool  # 문제가 이미 분명해서 건너뛴 단계면 False
    pick: QuickPick | None
    options: list[QuickOption]
    asked: bool  # 추천을 받아 둔 적이 있나


class QuickBranch(BaseModel):
    id: int
    text: str
    on: bool = True  # 골라 쓰는 가지인가. 힘든 점은 모은 것 가운데 필요한 것만 고른다
    head: bool = False  # 비슷한 생각을 묶은 제목. 고르지 않는다
    under: int | None = None  # 이 가지가 달린 제목


class QuickOut(BaseModel):
    """한 주제를 넓히고 좁히며 끝까지 가는 길. now가 None이면 결론까지 왔다."""

    steps: list[QuickStepOut]
    now: QuickStep | None
    branches: dict[QuickGather, list[QuickBranch]]  # 이 주제의 마인드맵에 모은 것
    cards: list[Card]  # 아이디어 카드
    deck: int
    map_id: int | None
    auto: bool  # 누르지 않아도 추천을 받아 둬도 되나 (AI에 보내도 된다고 한 글인가)
    meeting_id: int | None  # 회의에서 온 안건이면 그 회의
    mission_id: int | None  # 작게 해 볼 일이 아직 남아 있으면


class TrialOut(BaseModel):
    """정한 결론을 작게 시험해 볼까."""

    why: str  # 권하는 까닭. 권할 만큼 위험하지 않으면 빈 글
    tries: list[str]


class QuickPickIn(BaseModel):
    text: str = Field(default="", max_length=500)  # 모으는 단계를 마칠 때는 비워 둔다


class QuickWriteIn(BaseModel):
    text: str = Field(min_length=1, max_length=3000)


class QuickOnIn(BaseModel):
    on: bool


class QuickBranchIn(BaseModel):
    text: str = Field(min_length=1, max_length=NODE_TEXT_MAX)
