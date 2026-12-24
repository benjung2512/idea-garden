"""음성·손글씨를 글로 바꾸는 로컬 모델을 받는다. 버전과 파일 해시를 고정한다.

실행: python scripts/fetch_extract_models.py [받을 폴더] [handwriting] [speech]   (기본: backend/models/extract, 둘 다)

- handwriting (15MB, Apache-2.0): VerifiedIdiot/korean-handwriting-rec
- speech (240MB): SenseVoice-Small (Alibaba FunASR, FunASR Model License 1.1: 출처와 모델 이름을 밝혀야 함),
  Silero VAD (MIT)
"""
import hashlib
import sys
from pathlib import Path

import httpx

HF = "https://huggingface.co/{}/resolve/{}/{}"
HW = ("Rebeccaaaaaaaa/korean-handwriting-rec", "5daa70e3889a5bc4a6294ca47c584d387d00b654")
SV = ("csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17", "2365baeacb507f821a0c8120fcee3d484dba7a07")
FILES = {
    "handwriting": {
        "rec.onnx": (HF.format(*HW, "model/rec_korean_hw.onnx"), "30b50029ba534c22ee34b4a250f7cd79b6a74ff1439e6487835520710fbb314b"),
        "dict.txt": (HF.format(*HW, "model/ppocrv5_korean_dict.txt"), "94fc752de57272187764adaee70f02370ab6567feb9ea8ca0a03270835c707b1"),
    },
    "speech": {
        "sense-voice.onnx": (HF.format(*SV, "model.int8.onnx"), "c71f0ce00bec95b07744e116345e33d8cbbe08cef896382cf907bf4b51a2cd51"),
        "tokens.txt": (HF.format(*SV, "tokens.txt"), "f449eb28dc567533d7fa59be34e2abca8784f771850c78a47fb731a31429a1dc"),
        "silero_vad.onnx": (
            "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/silero_vad.onnx",
            "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
        ),
    },
}


def fetch(url: str, digest: str, out: Path) -> None:
    if out.exists() and hashlib.sha256(out.read_bytes()).hexdigest() == digest:
        return
    part = out.with_suffix(".part")
    h = hashlib.sha256()
    with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r, part.open("wb") as f:
        r.raise_for_status()
        for chunk in r.iter_bytes():
            h.update(chunk)
            f.write(chunk)
    if h.hexdigest() != digest:
        part.unlink()
        raise SystemExit(f"{out.name}: 해시가 달라요. 모델 파일이 바뀌었는지 확인하세요.")
    part.rename(out)
    print(f"{out.name}: {out.stat().st_size / 1e6:.0f}MB")


def main(args: list[str]) -> None:
    kinds = [a for a in args if a in FILES] or list(FILES)
    folder = next((Path(a) for a in args if a not in FILES), Path(__file__).resolve().parents[1] / "models" / "extract")
    for k in kinds:
        (folder / k).mkdir(parents=True, exist_ok=True)
        for name, (url, digest) in FILES[k].items():
            fetch(url, digest, folder / k / name)


if __name__ == "__main__":
    main(sys.argv[1:])
