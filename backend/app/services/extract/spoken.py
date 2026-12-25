"""말소리를 옮긴 글 다듬기: 떨어진 말끝 붙이기, 문장 끝에 마침표 찍기, 겹쳐 나온 글자 지우기.

SenseVoice는 우리말 띄어쓰기를 가끔 흩트리고("하 겠습니다"), 쉬는 자리마다 마침표를 찍는다.
없는 말을 짐작해 채우지는 않는다. 잘못 들은 낱말은 사용자가 확인 화면에서 고친다.
"""
import re

# 홀로 설 수 없는 말끝. 앞말에 붙인다
_TAIL = re.compile(
    r"(?<=[가-힣]) (?=(?:도록|겠[가-힣]+|습니다|습니까|었[가-힣]+|았[가-힣]+|였[가-힣]+|으니까|니까|지만|면서|는데|거든요|네요|군요|"
    r"을|를|은|는|에서|에게|으로|까지|부터|에|의)(?:[\s.,?!]|$))"
)
_STEM_TAIL = re.compile(r"(?<![가-힣])([가-힣]?(?:하|되|있|없|않|같)) (?=(?:고|면|며|지|게|니|다|던|자)(?:[\s.,?!]|$))")
_TWICE = re.compile(r"(?<=[가-힣])(을|를|들|은|는|에|의|용|만|지만|르게|웨어|고요|구요|니다)\1(?=[\s.,?!]|$|[가-힣]{1,2}(?:[\s.,?!]|$))")
_ON = r"(?!\s*(?:만|라고|라는|라며|라면|라서|다만|까|하고|하는|하며)(?![가-힣]))"  # "…합니다라고"처럼 말이 이어지는 자리
_FORMAL = re.compile(rf"([가-힣])(니다|니까)(?=\s*[가-힣A-Za-z0-9]){_ON}\s*")
_POLITE = re.compile(r"(고요|구요|거든요|네요|어요|아요|해요|세요|예요|에요|데요|죠)\s+(?=[가-힣A-Za-z0-9])(?!(?:라고|라는|하고|하는)(?![가-힣]))")
_CLOSED = re.compile(r"[다요죠까네야음함임]$")


def _end_formal(m: re.Match) -> str:
    # "합니다"처럼 앞 글자에 ㅂ 받침이 있어야 맺는 말이다 ("어머니다", "하니까"는 아니다)
    formal = (ord(m.group(1)) - 0xAC00) % 28 == 17
    return f"{m.group(1)}{m.group(2)}. " if formal else m.group()


def closed(text: str) -> bool:
    """말이 맺혔나."""
    return bool(_CLOSED.search(text.rstrip(" .,?!")))


def mend(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = _STEM_TAIL.sub(r"\1", _TAIL.sub("", text))
    text = _TWICE.sub(r"\1", text)
    text = re.sub(r"(고요|구요)니까(?=\s)", r"\1. 그러니까", text)
    # 말이 안 끝났는데 숨을 쉰 자리에 찍힌 마침표
    text = re.sub(r"([가-힣]+)\.(?=\s|$)", lambda m: m.group() if closed(m.group(1)) else m.group(1), text)
    return _POLITE.sub(r"\1. ", _FORMAL.sub(_end_formal, text)).strip()
