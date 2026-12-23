"""파일 하나를 글로 바꾸고 끝나는 프로세스: python -m app.services.extract.worker <종류> <파일> <모델 폴더>

표준 출력에 한 줄에 하나씩 JSON을 낸다: {"progress": 0.4} … {"text": …, "unsure": […], "scanned": …} 또는 {"error": …}
"""
import json
import os
import sys
from pathlib import Path

from app.services.extract import MAX_SCAN_PAGES, ExtractError
from app.services.extract import documents as docs


def scan_pdf(path: Path, models: Path, progress) -> tuple[str, list[str], str | None]:
    from app.services.extract.handwriting import MAX_SIDE, Reader

    reader = Reader(models / "handwriting")
    pdf = docs.open_pdf(path)
    texts, unsure = [], []
    total = len(pdf)
    n = min(total, MAX_SCAN_PAGES)
    for i in range(n):
        page = pdf[i]
        img = page.render(scale=MAX_SIDE / max(page.get_size())).to_numpy()  # BGR
        page.close()
        t, u = reader.read(img[:, :, :3].copy())
        texts.append(t)
        unsure += u
        progress((i + 1) / n)
    note = f"{total}쪽 가운데 앞 {n}쪽만 읽었어요." if total > n else None
    return docs.tidy("\n\n".join(texts)), unsure, note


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
        text = {".docx": docs.read_docx, ".hwpx": docs.read_hwpx, ".pdf": docs.read_pdf}[ext](path)
        if ext == ".pdf" and len("".join(text.split())) < 20 and (models / "handwriting" / "rec.onnx").exists():
            text, unsure, note = scan_pdf(path, models, progress)
            scanned = True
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
