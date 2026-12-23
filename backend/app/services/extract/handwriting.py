"""손글씨 사진 → 글. 줄 찾기(PP-OCR) + 한국어 손글씨 인식(korean-handwriting-rec, 15MB). CPU만 쓴다.

인식 모델이 띄어쓰기를 거의 내지 않아서, 글자 사이에 잉크가 없는 폭으로 되살린다.
2026-12-23 실측(한 사람이 또박또박 쓴 5장, 53줄): 글자 오류 2.1%, 띄어쓰기 F1 0.93. 흘려 쓴 메모는 이보다 나쁘다.
"""
import os
import re
from pathlib import Path

import cv2
import numpy as np

from app.services.extract import ExtractError
from app.services.extract.documents import reflow, tidy

# 줄 찾기(DETECT)는 글자 읽기(MAX_SIDE)보다 작은 그림으로 한다. 실측 최대 메모리: 기본 약 400MB, 작은 서버용 약 250MB.
# 작은 서버용도 또박또박 쓴 글은 비슷하게 읽고, 흘려 쓴 메모에서 조금 더 틀린다.
LOW_MEMORY = os.environ.get("OCR_LOW_MEMORY") == "1"  # Dockerfile.render에서 켠다
MAX_SIDE, DETECT_SIDE = (1600, 736) if LOW_MEMORY else (2000, 1280)
SPACE_GAP = 0.2  # 줄 높이에 견준 빈틈이 이보다 넓으면 띄어쓰기
UNSURE = 0.8  # 이보다 낮으면 "다시 봐 주세요"에 보여 준다
DROP = 0.5  # 이보다 낮으면 글자가 아닌 얼룩·그림으로 보고 버린다


class Reader:
    def __init__(self, model_dir: Path):
        from rapidocr import RapidOCR

        self.engine = RapidOCR(
            params={
                "Rec.model_path": str(model_dir / "rec.onnx"),
                "Rec.rec_keys_path": str(model_dir / "dict.txt"),
                "Det.limit_type": "max",
                "Det.limit_side_len": DETECT_SIDE,
                "Rec.rec_batch_num": 1,
                "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                "Global.use_cls": False,  # 멀쩡한 줄을 거꾸로 뒤집는 일이 있어 끈다
                "Global.log_level": "error",
            }
        )

    def read(self, img: np.ndarray) -> tuple[str, list[str]]:
        """(글, 확실하지 않은 줄들)"""
        img = _shrink(img)
        res = self._run(img)
        if res and np.median([_h(b) / _w(b) for b, *_ in res]) > 1.5:  # 옆으로 누운 사진
            turned = [cv2.rotate(img, r) for r in (cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_90_CLOCKWISE)]
            img, res = max(((t, self._run(t)) for t in turned), key=lambda x: np.mean([r[2] for r in x[1]] or [0]))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        lines = [(b, _with_spaces(gray, b, words, t), s) for b, t, s, words in res if s >= DROP and t.strip()]
        return layout(lines)

    def _run(self, img):
        o = self.engine(img, return_word_box=True, return_single_char_box=True)
        if o.boxes is None:
            return []
        return list(zip(o.boxes, o.txts, o.scores, o.word_results))


def _w(b) -> float:
    return max(float(np.ptp(b[:, 0])), 1.0)


def _h(b) -> float:
    return max(float(np.ptp(b[:, 1])), 1.0)


def _shrink(img: np.ndarray) -> np.ndarray:
    s = MAX_SIDE / max(img.shape[:2])
    return cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else img


def _with_spaces(gray: np.ndarray, box: np.ndarray, words, text: str) -> str:
    """이웃한 글자 가운데 사이에서 잉크가 없는 가장 긴 구간을 재서 띄어쓰기를 넣는다."""
    x0, y0 = np.maximum(box.min(0).astype(int), 0)
    x1, y1 = box.max(0).astype(int)
    crop = gray[y0:y1, x0:x1]
    chars = [(w[0], float(np.mean([p[0] for p in w[2]])) - x0) for w in words]
    if crop.size == 0 or len(chars) < 2 or "".join(c for c, _ in chars).replace(" ", "") != text.replace(" ", ""):
        return text
    paper = cv2.GaussianBlur(crop, (0, 0), 25)
    h = crop.shape[0]
    ink = (crop.astype(int) < paper.astype(int) - 25)[int(h * 0.12) : int(h * 0.88)].sum(0) > 1
    out = chars[0][0]
    for (_, a), (c, b) in zip(chars, chars[1:]):
        blank = run = 0
        for v in ink[int(max(a, 0)) : int(b) + 1]:
            run = 0 if v else run + 1
            blank = max(blank, run)
        out += (" " if blank / h > SPACE_GAP else "") + c
    return re.sub(r"\s+([.,!?])", r"\1", re.sub(r"\s+", " ", out)).strip()


def layout(lines: list[tuple[np.ndarray, str, float]]) -> tuple[str, list[str]]:
    """줄 상자들 → 위에서 아래로, 같은 높이면 왼쪽부터. 넓게 벌어진 곳은 문단을 나눈다."""
    if not lines:
        return "", []
    rows: list[list] = []
    for ln in sorted(lines, key=lambda x: x[0][:, 1].mean()):
        cy = ln[0][:, 1].mean()
        if rows and cy - np.mean([r[0][:, 1].mean() for r in rows[-1]]) < 0.5 * min(_h(ln[0]), _h(rows[-1][0][0])):
            rows[-1].append(ln)
        else:
            rows.append([ln])
    out, bottom = [], None
    for row in rows:
        row.sort(key=lambda x: x[0][:, 0].min())
        top = min(r[0][:, 1].min() for r in row)
        height = np.median([_h(r[0]) for r in row])
        gap = 0.0 if bottom is None else (top - bottom) / height
        for n, (box, text, _) in enumerate(row):
            left, right = box[:, 0].min(), box[:, 0].max()
            if n and left - out[-1][1] < height:  # 한 줄이 둘로 나뉜 것
                out[-1] = (out[-1][0] + " " + text, right, out[-1][2])
            else:  # 옆 단이나 멀리 떨어진 메모는 다른 줄로
                out.append((text, right, 0.0 if n else gap))
        bottom = max(r[0][:, 1].max() for r in row)
    # 네모 체크칸(☐)을 "미"로 읽는다. 그렇게 시작하는 줄이 여럿이면 목록으로 되돌린다
    boxed = [t.startswith("미") for t, *_ in out]
    if sum(boxed) >= 3 and sum(boxed) >= 0.4 * len(out):
        out = [("- " + t[1:].strip() if b else t, r, g) for (t, r, g), b in zip(out, boxed)]
    return tidy(reflow(out)), [t for _, t, s in lines if s < UNSURE]


def load_image(path: Path) -> np.ndarray:
    # 디코딩 전에 크기만 읽어, 작은 파일에 숨긴 엄청나게 큰 그림을 막는다
    from PIL import Image

    try:
        with Image.open(path) as im:
            if im.width * im.height > 60_000_000:
                raise ExtractError("사진이 너무 커요. 화면을 캡처하거나 크기를 줄여서 넣어 주세요.")
    except (OSError, Image.DecompressionBombError) as e:
        raise ExtractError("사진을 열지 못했어요. jpg나 png로 넣어 주세요.") from e
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)  # 사진에 적힌 회전 정보도 반영된다
    if img is None:
        raise ExtractError("사진을 열지 못했어요. jpg나 png로 넣어 주세요.")
    return img
