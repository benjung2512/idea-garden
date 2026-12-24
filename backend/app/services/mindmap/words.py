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

NAME_MAX = 24  # 가지 제목 글자 수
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
    if len(sentence) < 24:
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
_ASKING = re.compile(r"어떻게|어떨까|어떤가|왜 |뭐|무엇|무슨|얼마|않나|을까|ㄹ까|할까|될까")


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


def _close(w: Word, asking: bool = False, wish: bool = False) -> str:
    """마지막 낱말의 말끝을 메모처럼 닫는다. 바라는 일이면 '-기'로 ("나눠 사면 좋겠다" → "나눠 사기")."""
    ms = [m for m in w.morphs if not m.tag.startswith("S") or m.tag in {"SL", "SN", "SH"}]
    if not ms:
        return w.text
    if asking or ms[-1].tag == "ETN":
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
        if v.form == "좋" and any(m.form == "겠" for m in ms):  # 바람을 "좋음"으로 단정하지 않는다
            return before + "좋겠음"
        if not wish and ms[-1].tag == "EC" and ms[-1].form.endswith(("면", "는지", "은지", "ㄴ지", "ᆫ지", "을지", "ㄹ지", "ᆯ지")):  # "이런 게 있었으면", "언제 했는지"
            return w.text[: ms[-1].end - w.start]
        if wish:
            return before + stem + "기"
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


def _drop_wish(words: list[Word]) -> tuple[list[Word], bool]:
    """"…하면 좋겠다 / 편할 것 같다 / 어떨까" → 하려는 일만 남긴다."""
    for i in range(len(words) - 1, 0, -1):
        if words[i - 1].text.endswith("면") and words[i - 1].tags[-1:] == ["EC"]:
            stem = words[i].morphs[0].form if words[i].morphs else ""
            if stem in {"좋", "편하", "편"} and not re.search(r"겠|[을할]|텐데", words[i].text):  # "오면 좋잖아"는 바람이 아니다
                break
            if len(words) - i <= 3 and stem in {"좋", "편하", "편", "낫", "어떨까", "어떻", "어떠", "어떨", "되", "쓰", "어때"}:
                rest = words[:i]
                if len(rest) > 2 and rest[-2].text == "수":  # "들어볼 수 있으면" → "들어보기"
                    return rest[:-2], True
                if rest[-1].morphs[0].form in {"있", "생기"} and len(rest) <= 3:  # "이런 앱이 있으면 좋겠다"는 줄일 것이 없다
                    break
                if rest[-1].morphs[0].form in {"있", "생기"}:  # "…하는 기능이 있으면" → "…하는 기능"
                    return rest[:-1], False
                return rest, True
            break
    return words, False


def _drop_tail(words: list[Word]) -> list[Word]:
    """"나간다는 점이었다", "좋을 것 같다", "하는 방법이 있습니다"에서 알맹이 없는 끝을 뗀다."""
    # "개정판 문제도 있다" → "개정판 문제"
    if len(words) > 1 and words[-1].morphs and words[-1].morphs[0].form == "있" and words[-2].tags[-1:] == ["JX"]:
        noun = words[-2]
        if noun.text.endswith("도") and _is_noun_word(noun) and noun.morphs[0].form not in _HOLLOW | {"곳", "적", "분", "때"}:
            return words[:-1]
    for i in range(len(words) - 1, 0, -1):
        first = next((m for m in words[i].morphs), None)
        before = words[i - 1].tags
        if first and first.form in _HOLLOW and before and before[-1] == "ETM" and len(words) - i <= 3:
            rest = words[i + 1 :]
            # 뒤에 뜻이 있는 말(귀찮다, 비싸다…)이 오면 떼지 않는다
            if all(not r.has(NOUN) and any(m.form in {"같", "있", "많", "이", "들", "하", "좋"} for m in r.morphs) for r in rest):
                # "할 수도 있다", "할 필요가 없다"를 떼면 뜻이 달라진다
                if first.form == "수" or first.form == "필요" and any(m.form == "없" for r in rest for m in r.morphs):
                    continue
                words = words[:i]
                if len(words) > 1 and words[-1].morphs[0].form == "같":  # "짧은 영상 같은 거"
                    words = words[:-1]
                return _drop_tail(words)
    return words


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


_SAYING = re.compile(r"\s*(?:이?라[고는며]|고|하고|하며|는|란)\s*(?:\S+\s*){0,4}$")


def shorten(sentence: str, limit: int = NAME_MAX) -> str:
    """문장 하나 → 짧은 제목. 남의 말을 옮긴 문장이면 옮긴 말이 알맹이다."""
    quoted = inside_quotes(sentence)
    if quoted:
        s, e = quoted[-1]
        said = sentence[s + 1 : e - 1].strip()
        if len(said.split()) >= 2 and _SAYING.match(re.sub(r"[.!?]+$", "", sentence[e:])):
            # "아! 이런 앱이 있으면 좋겠다"의 "아!"는 뗀다
            said = re.sub(r"^(?:\S{1,3}[.!?…,]+\s+)+(?=\S+\s)", "", said)
            sentence = max(re.split(r"(?<=[.!?])\s+", said), key=len)  # 여러 문장을 옮겼으면 가장 긴 말
    title = _shorten(sentence, limit)
    # 짝을 잃은 따옴표는 지운다
    for a, b in ('""', "“”", "‘’"):
        if title.count(a) % 2 if a == b else title.count(a) != title.count(b):
            title = title.replace(a, "").replace(b, "")
    return title.strip()


def _shorten(sentence: str, limit: int) -> str:
    """길이에 들 때까지만 덜어 낸다: 꾸밈말 → 앞쪽 마디 → 왼쪽 낱말."""
    s = _FILLERS.sub("", re.sub(r"\([^)]*\)", "", sentence).strip())
    cued = bool(_CUE_HEAD.match(s))
    s = _CUE_HEAD.sub("", s)
    asking = s.endswith("?")
    s = re.sub(r"[.!?…~,\s]+$", "", s)
    s = re.sub(r"(?<=[가-힣]) (?:게|것이|것은|건|점이|점은) (?:뭐가 |뭐 |무엇이 |어떤 게 )?(?:있을까|있어|있지|있나|뭘까|뭐야|뭐지|무엇일까)요?$", " 점", s)
    words = analyze(s)
    if not words or not words[0].morphs:
        return ""
    while len(words) > 1 and _is_filler(words[0]):
        words = words[1:]
    words, wish = _drop_wish(words)
    asking = asking and not wish and words[-1].text != "점"
    if not asking and not wish:
        words = _drop_tail(words)
    stated = words[-1].morphs[-1:] and (words[-1].morphs[-1].form.endswith("다") or words[-1].tags[-1] == "ETM")
    asking = asking or not wish and not stated and bool(_ASKING.search(" ".join(w.text for w in words[-4:])))

    if cued:  # "또 하나는 시간 문제인데 …" → "시간 문제"
        head = _clauses(words)[0]
        if 0 < len(head) < len(words) and len(head) <= 4 and head[-1].has({"VCP"}) and _is_noun_word(head[-1]):
            return " ".join([*(w.text for w in head[:-1]), _close(head[-1])])

    def render(ws: list[Word]) -> str:
        return " ".join([*(w.text for w in ws[:-1]), _close(ws[-1], asking, wish)]).strip(" ,") if ws else ""

    def fits(ws: list[Word]) -> bool:
        return len(render(ws)) <= limit

    if fits(words):
        return render(words)
    words = [w for w in words if not (set(w.tags) <= {"MAG", "MAJ", "IC", "SP"} and w.text not in _ADVERB_KEEP)] or words
    # "가장 힘들었던 건 …라는 점": 꾸밈을 뗀 알맹이가 뒤에 온다
    for i, w in enumerate(words[1:-1], start=1):
        if w.text in {"건", "것은", "점은", "게"} and words[i - 1].tags[-1:] == ["ETM"] and sum(map(_is_noun_word, words[i + 1 :])):
            words = words[i + 1 :]
            break
    if fits(words):
        return render(words)
    # 물음은 앞에 주제가, 뒤에 부탁이 온다: "건강관리 앱을 만들고 싶은데 어떤 걸 고려해야 돼?"
    parts = _clauses(words)
    if asking and len(parts) > 1 and parts[-2][-1].morphs[-1].form.endswith(("데", "고", "서")):
        front = [w for p in parts[:-1] for w in p]
        if sum(map(_is_noun_word, front)) >= 2:
            words, asking = _drop_tail(front), False
            if fits(words):
                return render(words)
    # 뒤쪽이 하려는 말이다. 길이에 드는 가장 앞자리에서 시작하되, 앞말을 잃고 뜻이 안 통하는 자리는 건너뛴다
    def awkward(i: int) -> int:
        w, before = words[i], words[i - 1]
        first = w.morphs[0].form if w.morphs else w.text
        if w.tags[:1] in (["NNB"], ["NNBC"], ["VX"], ["XSN"]) or first in _HOLLOW | _LEAN:
            return 3
        # "만드는 | 방식이", "낮 | 시간에는", "첫 | 달": 앞말과 떨어지면 무슨 말인지 모른다
        if before.tags[-1:] in (["MM"], ["SN"], ["NR"]) or first in _PLAIN and before.tags[-1:] in (["ETM"], ["NNG"], ["JKG"]):
            return 2
        return 0 if _is_noun_word(w) else 1

    starts = [i for i in range(1, len(words)) if fits(words[i:])] or [len(words) - 1]
    kept = words[min(starts, key=awkward) :]
    # "쿠팡은"처럼 무엇에 대한 말인지는 자리가 있으면 되살린다
    topic = words[0]
    if (
        topic not in kept and topic.tags[-1:] == ["JX"] and _is_noun_word(topic) and topic.text[-1] in "은는"
        and not any(w.tags[-1:] in (["JX"], ["JKS"]) for w in kept) and fits([topic, *kept])
    ):
        kept = [topic, *kept]
    title = render(kept)
    return title if len(title) <= limit else title[:limit].rstrip() + "…"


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


def group_name(units: list[str], others: list[str], limit: int = NAME_MAX, opening: float = 0.3) -> str:
    """이 묶음에서 되풀이되고 다른 묶음에는 드문 이름말 한두 개. 되풀이되는 말이 없으면 "".

    opening: 첫 문장에 나온 말에 더할 점수 (글 전체의 주제는 대개 첫머리에 나온다)
    """
    here = [phrases(u) for u in units]
    there = [{n for p in phrases(u) for n in p.nouns} for u in others]
    inside: dict[str, int] = {}
    for ps in here:
        for n in {n for p in ps for n in p.nouns}:
            inside[n] = inside.get(n, 0) + 1

    def salience(n: str) -> float:
        if n in _PLAIN or inside.get(n, 0) < 2:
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
    first = ranked[0][1]
    for _, p in ranked[1:]:
        whole = " ".join(units)
        name = " · ".join(sorted((first.text, p.text), key=whole.find))  # 글에 나온 순서대로
        if not set(p.nouns) & set(first.nouns) and len(name) <= limit and not any(n in q for n in p.nouns for q in first.nouns):
            return name
    return first.text
