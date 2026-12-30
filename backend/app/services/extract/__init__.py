"""파일 → 글. 메모·음성·대화 문서·손글씨 사진을 글로 바꿔 마인드맵 자동 생성에 넘긴다.

모두 서버 안의 작은 모델로 처리하고 외부 AI로 보내지 않는다. 원본 파일은 처리 직후 지운다.
무거운 일은 따로 띄운 프로세스(worker.py)에서 해서, 끝나면 메모리가 돌아오고 깨진 파일이 앱을 멈추지 않는다.
"""
from pathlib import PurePath

TEXT = {".txt", ".md", ".markdown"}
DOC = {".docx", ".pdf", ".hwpx"}
AUDIO = {".m4a", ".mp3", ".wav", ".aac", ".ogg", ".oga", ".opus", ".webm", ".flac", ".amr", ".3gp", ".mp4"}
IMAGE = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

MB = 1024 * 1024
MAX_BYTES = {"text": 2 * MB, "document": 20 * MB, "audio": 150 * MB, "handwriting": 15 * MB}
MAX_PDF_BYTES = 80 * MB  # 피그마·필기 앱에서 뽑은 PDF는 몇 쪽이어도 수십 MB가 된다
MAX_AUDIO_MIN = 90  # 회의 한 번
MAX_SCAN_PAGES = 30  # 글자 정보가 없는 쪽(스캔·필기 앱 PDF)은 앞에서부터 이만큼만 손글씨로 읽는다
MAX_SCAN_SEC = 10 * 60  # 느린 서버에서는 쪽수를 못 채워도 여기서 멈추고 읽은 데까지 돌려준다


class ExtractError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 실패 이유."""


def max_bytes(name: str) -> int:
    return MAX_PDF_BYTES if name.lower().endswith(".pdf") else MAX_BYTES[kind_of(name)]


def kind_of(name: str) -> str:
    ext = PurePath(name).suffix.lower()
    for kind, exts in (("text", TEXT), ("document", DOC), ("audio", AUDIO), ("handwriting", IMAGE)):
        if ext in exts:
            return kind
    if ext in (".hwp", ".doc"):
        raise ExtractError(f"{ext[1:]} 파일은 아직 못 읽어요. PDF나 {'hwpx' if ext == '.hwp' else 'docx'}로 저장해서 넣어 주세요.")
    if ext in (".heic", ".heif"):
        raise ExtractError("heic 사진은 아직 못 읽어요. jpg로 바꾸거나 화면을 캡처해서 넣어 주세요.")
    raise ExtractError("읽을 수 없는 형식이에요. 글(txt, md), 문서(docx, pdf, hwpx), 음성, 사진을 넣을 수 있어요.")
