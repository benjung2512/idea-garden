"""우리말 다루기: 이어 쓴 글을 문장으로 끊고, 긴 문장을 짧은 가지 제목으로 줄인다.

제목은 원문의 낱말로만 만든다. 말끝만 메모처럼 바꾼다 ("의자에 계속 쌓인다" → "의자에 쌓임").
형태소 분석기(mecab-ko)의 사전은 파일을 그대로 비춰 읽어서 메모리를 적게 쓴다 (약 60MB, 부족하면 되돌려 준다).
"""
import logging
import re
import threading
from dataclasses import dataclass, field
from functools import lru_cache

log = logging.getLogger(__name__)
_lock = threading.Lock()

NAME_MAX = 50  # 가지 제목 글자 수
NOUN = {"NNG", "NNP", "SL", "SH", "XR", "XSN", "XPN"}
VERB = {"VV", "VA", "VX", "VCP", "VCN", "XSV", "XSA"}
JOSA = {"JKS", "JKC", "JKG", "JKO", "JKB", "JKV", "JKQ", "JX", "JC"}
ENDING = {"EC", "EF"}


@lru_cache(maxsize=1)
def _tagger():
    try:
        from mecab import MeCab
    except ImportError:  # 파이썬 3.13부터는 설치 파일이 없다
        log.warning("형태소 분석기(python-mecab-ko)가 없어 가지 제목을 문장 앞부분으로 대신함")
        return None
    return MeCab()


@dataclass
class Morph:
    form: str  # 원형 ("쌓인다" → "쌓이")
    tag: str
    start: int
    end: int


@dataclass
class Word:
    """띄어쓰기 한 덩이."""

    text: str
    start: int
    end: int
    morphs: list[Morph] = field(default_factory=list)

    @property
    def tags(self) -> list[str]:
        return [m.tag for m in self.morphs]

    def has(self, tags: set[str]) -> bool:
        return any(m.tag in tags for m in self.morphs)


@lru_cache(maxsize=1024)  # 같은 문장을 끊을 때, 이름 지을 때, 견줄 때 거듭 읽는다
def analyze(text: str) -> list[Word]:
    tagger = _tagger()
    words = [Word(m.group(), m.start(), m.end()) for m in re.finditer(r"\S+", text)]
    if tagger is None or not words:
        return words
    i = 0
    with _lock:
        parsed = tagger.parse(text)
    for x in parsed:
        while i < len(words) - 1 and x.span.start >= words[i].end:
            i += 1
        parts = x.feature.expression.split("+") if x.feature.expression and "/" in x.feature.expression else []
        if "+" in x.feature.pos and parts:
            for p in parts:
                form, tag = p.split("/")[:2]
                words[i].morphs.append(Morph(form, tag, x.span.start, x.span.end))
        else:
            words[i].morphs.append(Morph(x.surface, x.feature.pos, x.span.start, x.span.end))
    return words


# ---------------- 문장 끊기 ----------------
_QUOTED = re.compile(r"\"[^\"]{1,300}\"|“[^”]{1,300}”|‘[^’]{1,300}’|「[^」]{1,300}」|『[^』]{1,300}』")


def inside_quotes(text: str) -> list[tuple[int, int]]:
    """따옴표로 묶인 자리들 [시작, 끝)."""
    return [m.span() for m in _QUOTED.finditer(text)]


def breaks_off(line: str, following: str, strict: bool = False) -> bool:
    """뒤에 말이 더 와야 하는 줄인가 ("응답자의", "앱을 쓰는", "그리고,"). strict면 아주 뚜렷할 때만.

    following: 다음 줄. 뒷말이 있어야 분석기가 "응답자의"를 조사로 읽는다.
    """
    s = line.strip()
    if s.endswith((",", "，", "(", "·")):
        return True
    if re.search(r"[다요죠까음함임.!?…]$", s):  # 말이 맺혔다
        return False
    tail = s.split()[-4:]
    words = analyze(" ".join([*tail, *following.split()[:2]]))[: len(tail)]
    if not words or not words[-1].morphs:
        return False
    last = words[-1].tags[-1]
    if last in {"JKG", "JKO", "ETM", "MM", "JC"}:
        return True
    return not strict and last in {"JKS", "JKC"} or words[-1].text in {"및", "또는", "혹은", "그리고"}


_JOINERS = "그리고|그래서|근데|그런데|하지만|그러면|그럼|그다음에|그 다음에|또|아|일단|그니까|그러니까|또한|다만|게다가"
_AFTER = re.compile(rf"(?:{_JOINERS})(?:\s|$)")
_LONG = 60  # 부호 없이 이보다 길면 말로 적은 글로 본다


def join_lines(before: str, after: str) -> str:
    """갈라진 두 줄을 잇는다. 한글 문서는 낱말 중간에서도 줄이 바뀌므로("인터|뷰로", "있다|는") 붙일지 띄울지 가린다."""
    before, after = before.rstrip(), after.lstrip()
    a, b = before.split()[-1:], after.split()[:1]
    if a and b and re.search(r"[가-힣]$", a[0]) and re.match(r"[가-힣]", b[0]):
        lead = " ".join(before.split()[-3:-1] + [""])
        apart, glued = analyze(f"{lead}{a[0]} {b[0]}"), analyze(f"{lead}{a[0]}{b[0]}")
        # "아 | 이런 앱이": 감탄사나 "이런·나에게·다시"는 그 자체로 한 낱말이다
        alone = len(apart) > 1 and (apart[-2].tags[-1:] == ["IC"] or apart[-1].tags[:1] in (["MM"], ["NP"], ["MAG"], ["MAJ"]))
        if apart and apart[-1].morphs and not alone:
            stray = apart[-1].tags[0] in JOSA | ENDING | {"ETM", "ETN", "EP", "XSV", "XSA", "XSN", "VCP"}
            if stray or sum(len(w.morphs) for w in glued) < sum(len(w.morphs) for w in apart):
                return before + after
    return f"{before} {after}"


def split_spoken(sentence: str) -> list[str]:
    """부호 없이 이어진 글(음성을 옮긴 글 등)을 말끝과 이음말에서 끊는다."""
    # "~다."로 맺은 글말은 이미 한 문장이다. 안에 "…합니다 그래서"가 있으면 부호 없이 옮긴 말이다
    if len(sentence) < 24 or re.search(r"다\.[\"'”’)]?$", sentence) and not re.search(r"[습입합됩]니다\s+(?!라[고는]|하[고는])[가-힣]", sentence):
        return [sentence]
    long = len(sentence) >= _LONG
    words = analyze(sentence)
    quoted = inside_quotes(sentence)
    out, start = [], 0
    for a, b in zip(words, words[1:]):
        if any(s < a.end < e for s, e in quoted):
            continue
        if a.end - start < 8 or not a.morphs or b.tags[:1] in (["VX"], ["VCP"]):
            continue
        last, stem = a.morphs[-1], next((m for m in reversed(a.morphs) if m.tag in VERB), None)
        past = len(a.morphs) > 1 and a.morphs[-2].tag == "EP" and last.form == "어"  # "…했어"
        if last.tag in ENDING and (past or last.form.endswith(("다", "요", "거든", "잖아")) or last.tag == "EF"):
            # "…했다 라는", "…다 보니"처럼 이어지는 말은 끊지 않는다
            cut = last.form not in {"다가", "려다"} and not re.match(r"(라는|라고|하는|하고|싶|보니|말)", b.text)
        elif not long:
            cut = False
        elif _AFTER.match(sentence[b.start :]):
            strong = re.match(r"(그리고 또|아 그리고|근데|그래서|그 ?다음에)", sentence[b.start :])
            cut = last.tag in ENDING or bool(strong)
        else:  # "비슷비슷해 학교 이름만…": 형용사에 붙은 '아/어'는 말을 맺은 것이다
            cut = last.tag == "EC" and last.form in {"아", "어"} and stem.tag in {"VA", "XSA"} and _is_noun_word(b)
        if cut:
            out.append(sentence[start : a.end].strip())
            start = b.start
    out.append(sentence[start:].strip())
    return [s for s in out if s]


# ---------------- 이어짐과 바뀜 ----------------
_SHIFT = re.compile(
    r"^(?:(?:아|음|어|자|일단|그리고|그런데|근데)[, ]+)*"
    r"(또 ?한 ?가지|또 ?하나|또한|또 |다음(?:은|으로)|그 ?다음|둘째|셋째|넷째|첫째|첫 ?번째|두 ?번째|세 ?번째|네 ?번째|"
    r"마지막으로|무엇보다|한편|반면|다른 ?(?:얘기|이야기|문제)|이와 ?별개로|아 그리고|그리고 또|그건 그렇고)"
)
_GLUE = re.compile(r"^(그래서|그러면|그럼|그럴 때|그러니까|그렇게|왜냐하면|예를 들|이런|이렇게|그런 |그게|이게|그건|이건|특히|즉|덕분에|그러다)")


def link_after(sentence: str) -> float:
    """앞 문장과의 사이에 곱할 값. 1보다 크면 이야기가 바뀌는 자리, 작으면 이어지는 자리."""
    return 1.8 if _SHIFT.match(sentence) else 0.5 if _GLUE.match(sentence) else 1.0


def opens_topic(sentence: str) -> bool:
    return bool(_SHIFT.match(sentence))


# ---------------- 말을 여닫는 말 ----------------
_ANNOUNCE = re.compile(  # "오늘은 …에 대해서 한번 알아보도록 하겠습니다"
    r"^(?P<what>.{4,}?)(?:에 대(?:해서?|하여)|에 관해서?|[을를])\s*(?:(?:한번|한 번|조금|좀|같이|함께|간단히|간단하게|자세히|먼저)\s*)*"
    r"(?:알아|살펴|다뤄|다루어|배워|공부해|이야기해|얘기해|이야기|얘기|설명|소개|말씀)\s*(?:드리|하|보)?\S{0,3}\s*(?:하)?(?:겠습니다|겠어요|려고 합니다|게요|시죠|시다)[.!]?$"
)
_WHEN = re.compile(r"^.*(?:오늘은?|시간에는?|이번에는?|주제는|지금부터는?|여기서는?|그럼|이제|먼저)\s+")
_GREETING = re.compile(
    r"^(?:(?:네|예|자|아|어|음|여러분|모두|그럼|이상으로|들어 ?주셔서|와 ?주셔서|읽어 ?주셔서|오늘도?|정말|대단히)[, ]*)*"
    r"(?:안녕하(?:세요|십니까)|반갑습니다|감사합니다|고맙습니다|감사드립니다|수고하셨습니다|수고 많으셨습니다|잘 ?(?:들리|보이)(?:시나요|세요|시죠)|"
    r"(?:들리|보이)(?:시나요|세요|시죠))(?: 여러분)?[.!?~\s]*$"
)
_MOVING_ON = re.compile(r"(?:겠습니다|겠어요|게요|시죠|시다|봅니다)[.!]*$")
_STAGE = set("오늘 이번 다음 시간 시작 수업 강의 발표 내용 설명 소개 얘기 이야기 순서 차례 장 쪽 페이지 슬라이드 화면 말씀 한번 잠깐 마무리".split())


def announced(sentence: str) -> str:
    """무엇을 이야기하겠다고 알리는 말이면 그 '무엇' ("오늘은 빵 굽기에 대해 알아보겠습니다" → "빵 굽기")."""
    m = _ANNOUNCE.match(sentence.strip())
    if not m:
        return ""
    what = _WHEN.sub("", m.group("what")).strip(" ,")
    what = re.sub(r"(?:[을를] (?:만드|하|보)는 (?:것|방법)|[하되]는 것)$", "", what)
    return what if any(n not in _PLAIN and n not in _STAGE for p in phrases(what) for n in p.nouns) else ""


def is_chatter(sentence: str) -> bool:
    """인사나 진행하는 말뿐이라 담긴 생각이 없는 문장인가 ("그럼 살펴보도록 하겠습니다")."""
    s = sentence.strip()
    if _GREETING.match(s):
        return True
    if len(s) > 50 or not _MOVING_ON.search(s):
        return False
    return not any(n not in _PLAIN and n not in _STAGE for p in phrases(s) for n in p.nouns)


# ---------------- 긴 문장 → 짧은 제목 ----------------
_OPENING = set(
    "어 음 아 자 뭐 막 그 근데 그런데 그리고 그래서 그러니까 그니까 그러면 그럼 일단 또 또한 다만 하지만 사실 진짜 무엇보다 우선 "
    "특히 즉 한편 게다가 마지막으로 그다음에 이제 약간 아니 아무튼 하여튼 말씀하신 것처럼 결국 그럴 저는 나는 내가 제가 저도 나도".split()
)
_FILLERS = re.compile(r"^(?:(?:어|음|아|자|뭐|근데|그런데|그리고|일단|그니까|그러니까)[, ]+)+")
_CUE_HEAD = re.compile(r"^(그럴 때(?:는)?|또 ?하나는|또 ?한 ?가지는|(?:그 ?)?다음(?:은|으로는|으로|에)|(?:첫|두|세|네) ?번째(?:로는|로|는)|(?:첫|둘|셋|넷)째(?:로는|로|는)?)[, ]+")
_HOLLOW = {"것", "거", "게", "점", "경우", "셈", "편", "듯", "줄", "수", "생각", "일", "느낌", "때문", "방법", "필요"}
_LEAN = {"때", "앞", "뒤", "안", "밖", "중", "후", "전", "사이", "정도", "대로", "만큼", "곳", "분", "적", "쪽", "날", "데"}  # 앞말이 있어야 뜻이 통하는 말
_ADVERB_KEEP = {"안", "못", "잘", "더", "뭐", "왜", "어떻게"}


def _with_m(stem: str) -> str:
    """동사·형용사 줄기 → '-음/-ㅁ' 꼴."""
    if not stem or not "가" <= stem[-1] <= "힣":
        return stem
    code = ord(stem[-1]) - 0xAC00
    jong = code % 28
    if jong == 0:
        return stem[:-1] + chr(0xAC00 + code + 16)
    if jong == 17 and stem[-1] not in "좁잡입집씹접꼽업뽑굽":  # ㅂ → 우 (어렵 → 어려움)
        return stem[:-1] + chr(0xAC00 + code - 17) + "움"
    return stem + "음"


def _verb_head(surface: str, stem: str) -> str:
    """줄어든 말에서 줄기 앞까지. ("느껴진다", "지") → "느껴". 줄기를 못 찾으면 ""."""
    want = (ord(stem[-1]) - 0xAC00) // 28
    for i in range(len(surface) - 1, 0, -1):
        if (ord(surface[i]) - 0xAC00) // 28 == want:
            return surface[: i + 1 - len(stem)]
    return ""


def _close(w: Word) -> str:
    """맺지 않은 말끝을 메모처럼 닫는다 ("돈 정산도 귀찮고" → "귀찮음"). 이름말로 끝나면 조사만 뗀다."""
    ms = [m for m in w.morphs if not m.tag.startswith("S") or m.tag in {"SL", "SN", "SH"}]
    if not ms:
        return w.text
    if ms[-1].tag == "ETN":
        return w.text[: ms[-1].end - w.start]
    verbs = [i for i, m in enumerate(ms) if m.tag in VERB]
    if verbs and any(m.tag in ENDING | {"EP", "ETM"} for m in ms[verbs[-1] :]):
        v = ms[verbs[-1]]
        before, surface = w.text[: v.start - w.start], w.text[v.start - w.start : v.end - w.start]
        joined = [m for m in ms[: verbs[-1]] if m.start == v.start]  # 한 덩이로 줄어든 앞말
        if joined:
            before += _verb_head(surface, v.form) or "".join(m.form for m in joined if m.tag in VERB | NOUN)
        if v.tag == "VCP" and before:
            return before
        if v.form == "이" and not before:  # "뒤를 이었다"
            return "이음"
        stem = v.form
        if ms[-1].tag == "EC" and ms[-1].form.endswith(("면", "는지", "은지", "ㄴ지", "ᆫ지", "을지", "ㄹ지", "ᆯ지")):  # "이런 게 있었으면", "언제 했는지"
            return w.text[: ms[-1].end - w.start]
        jong = (ord(stem[-1]) - 0xAC00) % 28 if "가" <= stem[-1] <= "힣" else 0
        if jong == 8:  # ㄹ → ㄻ. "판다" → "팖"처럼 한 글자면 낯설어 그대로 둔다
            if len(before + stem) == 1:
                return w.text[: ms[-1].end - w.start]
            return before + stem[:-1] + chr(ord(stem[-1]) + 2)
        if any(m.tag == "EP" and m.form == "이" for m in ms[verbs[-1] :]):  # "쓰입니다"
            stem, jong = stem + "이", 0
        if jong == 17 and any(m.form == "니다" for m in ms[verbs[-1] :]):  # "키웁+니다"
            stem = stem[:-1] + chr(ord(stem[-1]) - 17)
        return before + _with_m(stem)
    end = w.end
    for m in reversed(ms):
        if m.tag not in JOSA:
            end = m.end
            break
    return w.text[: end - w.start]


def _clauses(words: list[Word]) -> list[list[Word]]:
    """이음말에서 나눈 마디들. "뭐가 있는지 기억이…"의 '는지'나 "작게 시작하다"의 '게'에서는 나누지 않는다."""
    out, cur = [], []
    for w, nxt in zip(words, [*words[1:], None]):
        cur.append(w)
        ms = [m for m in w.morphs if not m.tag.startswith("S")]
        if nxt is None or not ms or ms[-1].tag not in ENDING or nxt.tags[:1] in (["VX"], ["VCP"]):
            continue
        if ms[-1].form.endswith(("지", "게", "까")) and not ms[-1].form.endswith("니까"):
            continue
        if ms[-1].form.endswith("야") and nxt.morphs[0].form in {"되", "하"}:  # "내야 되고"
            continue
        if ms[-1].form in {"어", "아"} and not _is_noun_word(nxt):  # "막혀 느려진다"
            continue
        out.append(cur)
        cur = []
    return [*out, cur] if cur else out


def _is_noun_word(w: Word) -> bool:
    return w.has({"NNG", "NNP", "SL", "XR"})


def _is_filler(w: Word) -> bool:
    return w.text.strip(",") in _OPENING or bool(w.tags) and set(w.tags) <= {"IC", "MAJ", "SP"}


_SAYING = re.compile(r"\s*(?:이?라[고는며]|고|하고|하며|는|란|이?었?다|였다)\s*(?:\S+\s*){0,4}$")
_LINKS = re.compile(  # 앞 문장을 받는 말. 떼어 놓으면 무엇을 가리키는지 알 수 없다
    r"^(?:(?:이를|이것을|그를) (?:통해|위해|바탕으로|근거로)|이에(?: 따라)?|그 결과|이와 함께|이처럼|이렇듯|예를 들어|그렇기 때문에|"
    r"앞서 (?:언급했듯이|말한 것처럼|본 것처럼)|(?:설문|조사)(?:에서도 볼 수 있듯이| 결과(?:를 보면)?))[, ]+"
)


def _fit_josa(m: re.Match) -> str:
    """괄호를 뗀 자리의 조사를 앞말 받침에 맞춘다 ("성과(신청 수 등)을" → "성과를")."""
    pair = next(p for p in ("을를", "은는", "이가", "과와") if m.group(2) in p)
    return m.group(1) + pair[(ord(m.group(1)) - 0xAC00) % 28 == 0]


def _plain(sentence: str) -> str:
    """괄호 속 풀이, <초안> 같은 딱지, 앞 문장을 받는 말을 뗀 문장."""
    sentence = re.sub(r"([가-힣])\s*\([^)]*\)\s*(을|를|은|는|이|가|과|와)(?=\s)", _fit_josa, sentence)
    s = re.sub(r"\s*\([^)]*\)(?:\s+(?=(?:을|를|은|는|이|가|의|에|와|과)\s))?", "", re.sub(r"^\s*<[^<>]{1,15}>\s*", "", sentence)).strip()
    s = _LINKS.sub("", _FILLERS.sub("", s))
    return re.sub(r"[.!…~,\s]+$", "", re.sub(r"\s{2,}", " ", s))


def _words(s: str) -> list[Word]:
    """띄어쓰기 덩이들. 따옴표로 묶인 말은 자르지 않도록 이름말 한 덩이로 본다."""
    out: list[Word] = []
    quoted = inside_quotes(s)
    for w in analyze(s):
        span = next(((a, b) for a, b in quoted if a < w.end and w.start < b), None)
        if span is None:
            loose = w.tags and set(w.tags) <= JOSA | ENDING | {"VCP", "EP", "ETM", "SC"}
            if loose and out and out[-1].morphs[:1] and out[-1].morphs[0].form == "":  # ‘중고 거래’ 에
                head = out.pop()
                w = Word(s[head.start : w.end], head.start, w.end, [*head.morphs, *w.morphs])
            out.append(w)
            continue
        after = [m for m in w.morphs if m.start >= span[1]]
        if out and out[-1].start <= span[0] < out[-1].end:
            head = out.pop()
            out.append(Word(s[head.start : w.end], head.start, w.end, [Morph("", "NNG", span[0], span[1]), *after]))
        else:
            out.append(Word(w.text, w.start, w.end, [Morph("", "NNG", span[0], span[1]), *after]))
    return out


def _finish(words: list[Word], ended: bool = False) -> str:
    """낱말들을 이어 제목으로. 맺은 문장은 원문 말끝 그대로, 맺지 않은 말만 닫는다. ended: 원문이 마침표로 끝났다."""
    if not words:
        return ""
    last = words[-1]
    ms = [m for m in last.morphs if not m.tag.startswith("S") or m.tag in {"SL", "SN"}]
    closed = ended or ms and (ms[-1].tag == "EF" or ms[-1].tag == "EC" and ms[-1].form.endswith(("다", "요", "까", "자", "네")))
    asking = re.search(r"(?:텐데|까)[요.…]*$", last.text) or ms and ms[-1].tag in ENDING and ms[-1].form.endswith("지")  # 바람과 물음은 단정하는 말로 바꾸지 않는다
    end = last.text.rstrip(".!…,") if closed or asking or last.text.endswith("?") or last.morphs[:1] and last.morphs[0].form == "" else _close(last)
    return " ".join([*(w.text for w in words[:-1]), end]).strip(" ,")


def _end(w: Word) -> list[str]:
    """낱말의 마지막 형태소 (쉼표 같은 부호는 뺀다)."""
    return [t for t in w.tags if t not in {"SC", "SP", "SY", "SF", "SE", "SSO", "SSC", "SW"}][-1:]


def ends_with_noun(line: str) -> bool:
    """이름말로 끝나는 줄인가 ("시장 조사 결과", "가게를 연 배경 (초안)")."""
    words = analyze(_plain(line))
    return bool(words) and bool(words[-1].morphs) and (_end(words[-1]) or [""])[0] in NOUN | {"ETN", "XSN", "SN", "SL"}


def ends_like_sentence(line: str) -> bool:
    """풀이말로 끝나거나 뒷말이 더 와야 하는 말인가 ("금방 나간다", "금방 나가는")."""
    words = analyze(line)
    if words and words[-1].morphs:
        return _end(words[-1])[:1] in (["EF"], ["EC"], ["ETM"], ["EP"])
    return bool(re.search(r"(?:니다|한다|이다|했다|세요|어요)$", line))


def _is_subject(w: Word) -> bool:
    return _end(w) == ["JKS"] or _end(w) == ["JX"] and w.text.rstrip(",")[-1:] in "은는" and not {"JKB", "EC", "EF"} & set(w.tags)


def _modifiers(words: list[Word], whole: bool) -> list[tuple[int, int]]:
    """이름말을 꾸미는 마디 [시작, 끝). "[손님이 남긴] 쪽지를". whole이면 꾸밈 속 임자말까지 넣는다."""
    out = []
    for e in range(len(words) - 1):
        nxt = words[e + 1]
        if _end(words[e]) != ["ETM"] or not nxt.morphs or nxt.morphs[0].form in _HOLLOW | _LEAN or not _is_noun_word(nxt):
            continue
        b = e
        while b > 0:
            w = words[b - 1]
            if _end(w) == ["JX"] or w.text.endswith(",") or _end(w) == ["ETM"] and b < e:
                break
            if _end(w) == ["JKS"]:
                b -= whole
                break
            b -= 1
        out.append((b, e + 1))
    return out


def shorten(sentence: str, limit: int = NAME_MAX) -> str:
    """문장 하나 → 가지 제목. 길이에 들면 문장 그대로, 길면 임자말과 풀이말을 남기고 꾸밈말과 앞 마디를 덜어 낸다."""
    ended = bool(re.search(r"[.!]\s*$", sentence))
    s = _plain(sentence)
    cued = _CUE_HEAD.match(s)
    if cued and len(s) > cued.end() + 3:
        s = s[cued.end() :]
    words = _words(s)
    if not words or not words[0].morphs:
        return ""
    while len(words) > 1 and _is_filler(words[0]):
        words = words[1:]
    if cued:  # "또 하나는 시간 문제인데 …", "둘째는 '자리 부족'이다" → 이름만
        head = _clauses(words)[0]
        last = head[-1]
        if len(head) <= 6 and last.has({"VCP"}) and (len(head) < len(words) or len(head) <= 3):
            if _is_noun_word(last) or len(head) > 1:
                return _bare(" ".join([*(w.text for w in head[:-1]), _close(last) if _is_noun_word(last) else ""]))
    title = _finish(words, ended)
    if len(title) <= limit:
        return _bare(title)

    for a, e in inside_quotes(s)[::-1]:  # 남의 말이나 물음을 옮긴 문장이면 옮긴 말이 알맹이다
        said = re.sub(r"^(?:\S{1,3}[.!?…,]+\s+)+(?=\S+\s)", "", s[a + 1 : e - 1].strip())
        if len(said) >= 12 and _SAYING.match(s[e:]):
            return shorten(max(re.split(r"(?<=[.!?])\s+", said), key=len), limit)

    parts = _clauses(words)
    topic = _topic_of(words, parts)
    # 앞 마디를 떼어 낸 자리, 그리고 "무엇은" 다음에서 이어 붙일 만한 자리들
    heads = {sum(map(len, parts[:k])): 0.6 * k for k in range(len(parts))}
    for i in range(1, len(words)):
        heads.setdefault(i, 0.5 + 0.6 * sum(sum(map(len, parts[: k + 1])) <= i for k in range(len(parts))))
    best, best_score = "", -1e9
    for i, cost in heads.items():
        rest = words[i:]
        loss = _awkward(i, words)
        for front in ([[], topic] if topic and i >= len(topic) and words.index(topic[-1]) < i else [[]]):
            if front and any(map(_is_topic, rest)):
                continue
            for ws, dropped in _lighter([*front, *rest]):
                title = _finish(ws, ended)
                if len(title) > limit:
                    continue
                score = (
                    3.0 * any(map(_is_subject, ws))
                    + 0.08 * len(title)
                    - cost
                    - 1.5 * loss
                    - dropped
                    - 2.5 * _tangled(ws)
                    - 2.0 * (len([w for w in ws if _is_noun_word(w)]) < 2)
                )
                if score > best_score:
                    best, best_score = title, score
    if not best and (m := re.search(r"[.!?]\s+(?=\S)", s)) and m.start() >= 8:  # 묶음표 안에 문장이 여럿일 때
        return shorten(s[: m.start()], limit)
    return _bare(best or _finish(words, ended)[:limit].rstrip() + "…")


def _bare(title: str) -> str:
    """통째로 따옴표에 싸인 제목은 벗기고, 짝을 잃은 따옴표는 지운다."""
    title = title.strip()
    if inside_quotes(title) == [(0, len(title))]:
        title = title[1:-1].strip()
    for a, b in ('""', "“”", "‘’"):
        if title.count(a) % 2 if a == b else title.count(a) != title.count(b):
            title = title.replace(a, "").replace(b, "")
    return title.strip()


def _is_topic(w: Word) -> bool:
    return _is_subject(w) and _end(w) == ["JX"]


def _topic_of(words: list[Word], parts: list[list[Word]]) -> list[Word]:
    """무엇에 대한 말인지: 문장 앞쪽의 "우리 가게는". "~가"는 뒤 마디까지 이어지는 "~하고"일 때만 믿는다."""
    for i, w in enumerate(words[:8]):
        if not _is_subject(w):
            continue
        end = parts[0][-1].morphs
        if not _is_topic(w) and not (w in parts[0] and end and end[-1].form.endswith(("고", "며"))):
            continue
        b = i
        while b > 0 and _end(words[b - 1]) in (["NNG"], ["NNP"], ["SL"], ["JKG"], ["MM"], ["NP"], ["XSN"], ["NR"], ["SN"]):
            b -= 1
        return words[b : i + 1] if _is_noun_word(w) or w.tags[:1] == ["NP"] else []
    return []


def _lighter(words: list[Word]):
    """점점 가벼운 꼴과 잃은 정도: 그대로 → 꾸밈 부사를 뺀 것 → 꾸미는 마디를 긴 것부터 뺀 것."""
    yield words, 0.0
    words = [w for i, w in enumerate(words) if not (set(w.tags) <= {"MAG", "MAJ", "IC", "SC"} and w.text.strip(",") not in _ADVERB_KEEP and (i == 0 or _end(words[i - 1]) != ["NNG"]))] or words
    yield words, 0.1
    for whole in (False, True):
        gone: set[int] = set()
        cost = 0.3
        for b, e in sorted(_modifiers(words, whole), key=lambda x: x[0] - x[1]):
            gone |= set(range(b, e))
            left = _end(words[b - 1]) if b else []  # 꾸밈 속 임자말이나 매듭 안 진 말이 홀로 남으면 뜻이 바뀐다
            cost += 0.5 if whole and left != ["ETM"] else 1.6 if left == ["JKS"] else 3.0 if left in (["ETM"], ["NNG"], ["NNP"], ["JC"], ["JKG"], ["JKO"], ["MM"]) else 0.7
            yield [w for i, w in enumerate(words) if i not in gone], cost


def _tangled(ws: list[Word]) -> bool:
    """풀이말 없이 임자말만 잇달아 남았나 ("방법이 응답자가 …")."""
    waiting = False
    for w in ws:
        if waiting and _is_subject(w):
            return True
        if _end(w) == ["JKS"]:
            waiting = True
        elif w.has(VERB):
            waiting = False
    return False


def _awkward(i: int, words: list[Word]) -> int:
    """i번째 낱말에서 시작하면 앞말을 잃어 뜻이 안 통하나 (0 괜찮음 ~ 3 안 통함)."""
    if i == 0:
        return 0
    w, before = words[i], words[i - 1]
    first = w.morphs[0].form if w.morphs else w.text
    if (
        re.match(r"이?라[고는며]", w.text)  # "… | 라는 생각"
        or first == "하" or w.text == "한" and _end(before) == ["EC"]  # "기다리게 | 한 뒤"
        or _end(before) in (["JKO"], ["JKS"]) and (w.has(VERB) or w.tags[:1] in (["NR"], ["SN"]))  # "문제를 | 해결하기"
    ):
        return 3
    if w.tags[:1] in (["NNB"], ["NNBC"], ["VX"], ["XSN"], ["VCP"]) or first in _HOLLOW | _LEAN or _end(w) == ["EC"]:
        return 3
    # "만드는 | 방식이", "낮 | 시간에는", "첫 | 달", "영수증 | 정리"
    if _end(before) in (["MM"], ["SN"], ["NR"], ["NNG"], ["NNP"], ["SL"], ["XSN"], ["ETN"], ["NP"], ["JKG"], ["JC"]) or _end(w) == ["ETM"] and not w.has(NOUN):
        return 2
    if _end(before) == ["JKB"] and w.has({"VV", "XSV"}):  # "지원 사업에 | 지원하기"
        return 2
    if _end(before) == ["ETM"]:
        return 2 if first in _PLAIN else 1
    return 0 if _is_noun_word(w) or w.tags[:1] == ["NP"] else 1


# ---------------- 묶음 이름 ----------------
_PLAIN = set(
    "사람 경우 때문 정도 우리 자기 하나 모두 이상 이하 방법 문제 생각 부분 가지 다음 지금 오늘 매일 매주 매번 매년 요즘 처음 마지막 "
    "이야기 얘기 말 일 때 점 것 거 수 등 중 후 전 안 밖 앞 뒤 위 아래 사이 시간 시기 년 월 주 달 개 명 번 안녕 필요 가능 불편 "
    "느낌 기준 상태 좋음 관련 내용 결과 이유 친구 애 나 내 작년 올해 내년 내일 어제 하루 한 두 세 정말 진짜 대신 기존 자체 실제 "
    "방식 장소 기능 물건 모습 형태 역할 학기 초 말 반대 이용 사용 확인 설명 추가 결국 최근 다만 여러 대부분 계속 조금 전체 포함 제공 고려 최소 최대".split()
)


@dataclass
class Phrase:
    text: str
    nouns: list[str]
    subject: bool


@lru_cache(maxsize=1024)
def phrases(sentence: str) -> list[Phrase]:
    """이름말 덩어리들. "중고 전공책을" → 중고 전공책."""
    words = analyze(sentence)
    out: list[Phrase] = []
    run: list[tuple[str, list[str]]] = []

    def push(subject: bool):
        nonlocal run
        if run:
            cuts = {(k, len(run)) for k in range(len(run))} | {(0, k) for k in range(1, len(run))}
            for k, e in sorted(cuts):  # 앞뒤 조각도 후보로 ("선생님 프로필" → 선생님, 프로필)
                part = run[k:e]
                text = " ".join(t for t, _ in part)
                nouns = [n for _, ns in part for n in ns]
                if len(part) <= 3 and len(text) <= 14 and len(text) >= 2:
                    out.append(Phrase(text, nouns, subject))
        run = []

    for w in words:
        ms = [m for m in w.morphs if not m.tag.startswith("S") or m.tag in {"SL", "SN"}]
        n = 0
        while n < len(ms) and ms[n].tag in NOUN | {"SN"}:
            n += 1
        nouns = [m.form for m in ms[:n] if m.tag in {"NNG", "NNP", "SL", "XR"}]
        if not nouns or ms[0].tag == "SN" or (len(ms) > n and ms[n].tag in {"XSV", "XSA", "VCP", "VV", "VA", "NNB", "NNBC"}):
            push(False)
            # "주문하면", "문제인데"의 앞말도 이름이 될 수 있다
            if nouns and ms[0].tag != "SN":
                run = [(w.text[: ms[n - 1].end - w.start], nouns)]
                push(False)
            continue
        run.append((w.text[: ms[n - 1].end - w.start], nouns))
        rest = [m.tag for m in ms[n:]]
        if rest or w.text[-1:] in ",.!?":
            push(bool(rest) and rest[0] in {"JKS", "JX", "JKO"})
    push(False)
    return out


def group_name(units: list[str], others: list[str], opening: float = 0.3, share: float = 0.0) -> str:
    """이 묶음에서 되풀이되고 다른 묶음에는 드문 이름말 하나. 마땅한 말이 없으면 "".

    opening: 첫 문장에 나온 말에 더할 점수 (글 전체의 주제는 대개 첫머리에 나온다)
    share: 문장 가운데 이만큼은 그 말을 담고 있어야 이름으로 쓴다
    """
    here = [phrases(u) for u in units]
    there = [{n for p in phrases(u) for n in p.nouns} for u in others]
    inside: dict[str, int] = {}
    for ps in here:
        for n in {n for p in ps for n in p.nouns}:
            inside[n] = inside.get(n, 0) + 1

    def salience(n: str) -> float:
        if n in _PLAIN or inside.get(n, 0) < max(2, share * len(units)):
            return 0.0
        out = sum(n in t for t in there)
        rate_in, rate_out = inside[n] / len(units), out / max(len(others), 1)
        return inside[n] * (rate_in / (rate_in + rate_out))

    scored: dict[str, tuple[float, Phrase]] = {}
    for i, ps in enumerate(here):
        for p in ps:
            if p.nouns[-1] in _PLAIN and len(p.nouns) == 1:
                continue
            vals = [salience(n) for n in dict.fromkeys(p.nouns)]
            if not any(vals):
                continue
            # 되풀이되는 말끼리 붙은 이름이 가장 좋고, 한 번만 나온 말이 붙으면 덜 좋다
            score = sum(vals) / len(vals) + 0.4 * (len(vals) > 1 and all(vals)) + 0.4 * p.subject + opening * (i == 0)
            if p.text not in scored or scored[p.text][0] < score:
                scored[p.text] = (score, p)
    ranked = sorted(scored.values(), key=lambda x: -x[0])
    if not ranked:
        return ""
    return re.sub(r"(?<=[가-힣]{2})들$", "", ranked[0][1].text)
