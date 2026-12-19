"""5 Whys 답 살피기 (경량 계층: 규칙 + 임베딩, LLM 호출 없음).

답을 저장하기 전에 화면이 한 번 물어본다. 신호가 있으면 화면은 다음 "왜"를 바로 묻지 않고
사용자에게 고르게 한다 (AI는 제안만, 결정은 사용자).

- stuck   : "모르겠다" 같은 답(unknown), 아주 짧은 답(short), 앞 답과 거의 같은 답(repeat)
            → "여기서 멈출까요, 다른 쪽에서 볼까요?"
- bedrock : 사람의 본성·사회 구조 수준의 답(nature/society). 더 물어도 바꿀 수 있는 원인이 나오기 어렵다
            → 바로 윗단계 답을 원인 후보로 보여 준다.

임베딩 유사도의 범위는 모델마다 다르다(e5는 0.8~0.95에 몰리고, Gemini는 더 넓게 퍼진다).
그래서 문턱값은 임베딩 종류별 설정값(WHYS_*_SIM_E5 / _GEMINI / _FAKE)으로 둔다.
2026-12-19 e5 실측: 같은 말 바꿔 쓰기 0.928~0.948, 다른 원인 0.83~0.88 / 본성·사회 문장 0.898~0.994,
보통 원인 0.83~0.88(예외 "사람들이 기록을 귀찮아해서" 0.914). Gemini 값은 아직 실측 전.
"""
import re
from dataclasses import dataclass

from app.core.config import Settings
from app.ml.embedder import Embedder

# 답이 떠오르지 않을 때의 말. 문장 맨 앞이나 답 전체로만 본다 ("잘 모르는 사람이 많아서"는 정상 답).
_UNKNOWN = re.compile(
    r"^(음+|흠+|글쎄요?|어+|그게)?[\s.,…~]*(잘\s*)?(모르겠|몰라|모름|모르겟|막혀|막혔|생각이\s*안|안\s*떠올|떠오르지\s*않|글쎄)"
)
_FILLER = re.compile(r"^(그냥|딱히|별로|없어|없음|없어요|글쎄|음+|흠+|ㅇㅇ|ㄴㄴ|ㅎ+|ㅋ+|\?+|\.+|-+)$")

# 본성·사회 구조를 말할 때 흔히 쓰는 말. 임베딩이 놓쳐도 잡히도록 규칙을 먼저 본다.
_NATURE = re.compile(
    r"(^(사람은|사람이란|인간이란|사람이라면)\s|본성|본능|천성|인간은|인간이니까|인간이라서|사람은\s*(원래|누구나|다)|사람이니까|누구나\s*다|"
    r"원래\s*(다\s*그|사람|그래|그렇|그런)|다들\s*원래|원래\s*귀찮|(찾는|하는|좋아하는|싫어하는)\s*동물)"
)
_SOCIETY = re.compile(
    r"(사회\s*구조|구조적|자본주의|경쟁\s*사회|사회가\s*(원래|그렇|경쟁|그런)|세상이\s*(원래|그렇|그런)|"
    r"한국\s*사회|어쩔\s*수\s*없(는\s*(일|거|것)|잖|[어지다죠][.!~]*$)|문화가\s*원래|시스템이\s*원래)"
)

# 임베딩으로 비교할 본성·사회 구조 예문 (nature 앞쪽, society 뒤쪽)
BEDROCK_NATURE = [
    "사람은 원래 귀찮아한다",
    "인간의 본성이 그렇다",
    "사람들은 원래 게으르다",
    "사람은 누구나 편한 걸 좋아한다",
    "원래 다 그런 거다",
]
BEDROCK_SOCIETY = [
    "사회 구조가 그렇게 되어 있다",
    "세상이 원래 그렇다",
    "어쩔 수 없는 일이다",
]


@dataclass
class WhysSignal:
    kind: str  # stuck | bedrock
    reason: str  # unknown | short | repeat | nature | society
    candidate: str | None = None  # bedrock: 바로 윗단계 답 (원인 후보). 첫 답이면 None
    similar_to: str | None = None  # repeat: 겹치는 앞 답


def _content(text: str) -> str:
    """띄어쓰기·문장 기호를 뺀 글자만."""
    return re.sub(r"[\s.,!?~…·'\"“”‘’()\-]", "", text)


def _bigrams(s: str) -> set[str]:
    return {s[i : i + 2] for i in range(len(s) - 1)} or {s}


def char_overlap(a: str, b: str) -> float:
    """글자 두 개씩 겹치는 비율 (Jaccard). 임베딩 없이도 거의 같은 답을 잡는다."""
    ca, cb = _content(a), _content(b)
    if not ca or not cb:
        return 0.0
    if len(ca) >= 4 and len(cb) >= 4 and (ca in cb or cb in ca):
        return 1.0
    x, y = _bigrams(ca), _bigrams(cb)
    return len(x & y) / len(x | y)


def threshold(settings: Settings, name: str) -> float:
    """임베딩 종류별 문턱값. 모르는 종류면 e5 값."""
    kind = settings.embedder if settings.embedder in ("e5", "gemini", "fake") else "e5"
    return float(getattr(settings, f"whys_{name}_sim_{kind}"))


class _ProtoCache:
    """본성·사회 예문 임베딩은 한 번만 계산한다 (임베더마다)."""

    def __init__(self):
        self._by_embedder: dict[int, list[list[float]]] = {}

    def get(self, embedder: Embedder) -> list[list[float]]:
        key = id(embedder)
        if key not in self._by_embedder:
            self._by_embedder[key] = embedder.embed(BEDROCK_NATURE + BEDROCK_SOCIETY)
        return self._by_embedder[key]


_protos = _ProtoCache()


def _cos(a: list[float], b: list[float]) -> float:
    from app.ml.embedder import cosine

    return cosine(a, b)


def detect(
    answer: str,
    previous_answers: list[str],
    embedder: Embedder,
    settings: Settings,
    statement: str | None = None,
) -> WhysSignal | None:
    """답 하나를 보고 신호를 돌려준다. 없으면 None.

    previous_answers: 이번 묶음에서 이미 답한 "왜"의 답 (오래된 순). 마지막이 바로 윗단계.
    statement: 묶음 한 문장 (왜 0). 반복 비교에만 쓰고 원인 후보로는 쓰지 않는다.
    """
    text = answer.strip()
    content = _content(text)

    if not content or _UNKNOWN.search(text) or _FILLER.match(content):
        return WhysSignal("stuck", "unknown")

    candidate = previous_answers[-1] if previous_answers else None

    # 1) 규칙: 본성·사회 구조 말투
    if _SOCIETY.search(text):
        return WhysSignal("bedrock", "society", candidate=candidate)
    if _NATURE.search(text):
        return WhysSignal("bedrock", "nature", candidate=candidate)

    earlier = [a for a in previous_answers if a.strip()] + ([statement] if statement and statement.strip() else [])

    # 2) 글자로 거의 같은 앞 답
    for prev in reversed(earlier):
        if char_overlap(text, prev) >= settings.whys_repeat_char_overlap:
            return WhysSignal("stuck", "repeat", similar_to=prev)

    if len(content) < settings.whys_short_min_chars:
        return WhysSignal("stuck", "short")

    # 3) 임베딩: 뜻이 거의 같은 앞 답, 본성·사회 예문과 가까운 답
    vecs = embedder.embed([text] + earlier)
    me, others = vecs[0], vecs[1:]
    rep = threshold(settings, "repeat")
    best = max(((_cos(me, v), a) for v, a in zip(others, earlier)), default=(0.0, None))
    if best[1] is not None and best[0] >= rep:
        return WhysSignal("stuck", "repeat", similar_to=best[1])

    protos = _protos.get(embedder)
    sims = [_cos(me, p) for p in protos]
    top = max(range(len(sims)), key=lambda i: sims[i])
    if sims[top] >= threshold(settings, "bedrock"):
        reason = "nature" if top < len(BEDROCK_NATURE) else "society"
        return WhysSignal("bedrock", reason, candidate=candidate)
    return None
