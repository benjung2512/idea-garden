"""파일 하나를 글로 바꾸고 끝나는 프로세스: python -m app.services.extract.worker <종류> <파일> <모델 폴더>

표준 출력에 한 줄에 하나씩 JSON을 낸다: {"progress": 0.4} … {"text": …, "unsure": […], "scanned": …} 또는 {"error": …}
"""
import json
import os
import sys
import time
from pathlib import Path

from app.services.extract import MAX_SCAN_PAGES, MAX_SCAN_SEC, ExtractError
from app.services.extract import documents as docs


MIN_CHARS = 20  # 한 쪽의 글자가 이보다 적으면 스캔하거나 손으로 쓴 쪽으로 본다


def read_pdf(path: Path, models: Path, progress) -> tuple[str, list[str], str | None, bool]:
    """(글, 확실하지 않은 줄, 알릴 말, 손글씨로 읽은 쪽이 있는지). 글자 정보가 없는 쪽만 그림으로 바꿔 읽는다."""
    pdf = docs.open_pdf(path)
    texts = [docs.read_pdf(pdf, i) for i in range(len(pdf))]
    blank = [i for i, t in enumerate(texts) if len("".join(t.split())) < MIN_CHARS]
    unsure: list[str] = []
    note = None
    todo = blank[:MAX_SCAN_PAGES]
    seen = False
    if todo and (models / "handwriting" / "rec.onnx").exists():
        from app.services.extract.handwriting import MAX_SIDE, Reader

        reader = Reader(models / "handwriting")
        started = time.monotonic()
        done = 0
        for n, i in enumerate(todo, start=1):
            if done and time.monotonic() - started > MAX_SCAN_SEC:
                break
            page = pdf[i]
            img = page.render(scale=MAX_SIDE / max(page.get_size())).to_numpy()  # BGR
            page.close()
            t, u = reader.read(img[:, :, :3].copy())
            if len(t) > len(texts[i]):
                texts[i] = t
                unsure += u
                seen = True
            done = n
            progress(n / len(todo))
        if len(blank) > done:
            note = f"글자 정보가 없는 쪽이 {len(blank)}쪽이라 앞에서부터 {done}쪽만 읽었어요."
    elif len(blank) == len(pdf) and not any(texts):
        raise ExtractError("스캔하거나 손으로 쓴 PDF 같아요. 지금 서버에서는 글자를 고를 수 있는 PDF만 읽을 수 있어요.")
    return docs.join_pages(texts), unsure, note, seen


def run(kind: str, path: Path, models: Path, progress) -> dict:
    unsure: list[str] = []
    note = None
    scanned = False
    if kind == "text":
        text = docs.tidy(docs.decode(path.read_bytes()))
    elif kind == "audio":
        from app.services.extract.speech import transcribe

        text = transcribe(path, models / "speech", progress)
    elif kind == "handwriting":
        from app.services.extract.handwriting import Reader, load_image

        img = load_image(path)
        text, unsure = Reader(models / "handwriting").read(img)
    else:
        ext = path.suffix.lower()
        if ext == ".pdf":
            text, unsure, note, scanned = read_pdf(path, models, progress)
        else:
            text = {".docx": docs.read_docx, ".hwpx": docs.read_hwpx}[ext](path)
    if not text:
        what = {"audio": "말소리를", "handwriting": "글씨를"}.get(kind, "글을")
        raise ExtractError(f"파일에서 {what} 찾지 못했어요.")
    return {"text": text, "unsure": unsure, "note": note, "scanned": scanned}


def main() -> None:
    # 라이브러리가 찍는 말이 결과에 섞이지 않게, 원래 표준 출력은 따로 잡아 둔다
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    os.nice(10)  # 앱 응답이 먼저

    def emit(d: dict) -> None:
        out.write(json.dumps(d, ensure_ascii=False) + "\n")
        out.flush()

    kind, path, models = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    try:
        emit(run(kind, path, models, lambda p: emit({"progress": round(p, 2)})))
    except ExtractError as e:
        emit({"error": str(e)})


if __name__ == "__main__":
    main()
