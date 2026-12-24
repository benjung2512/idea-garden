"""마인드맵 자동 생성용 로컬 임베딩 모델을 받는다 (약 40MB, Apache-2.0).

실행: python scripts/fetch_mindmap_model.py [받을 폴더]   (기본: backend/models/mindmap)
버전과 파일 해시를 고정해, 배포할 때마다 같은 모델인지 확인한다.
"""
import hashlib
import sys
from pathlib import Path

import httpx

REPO = "exp-models/dragonkue-KoEn-E5-Tiny-ONNX"
REVISION = "5cf599a8cd6577f2f12a026130ad50132e472cfd"
FILES = {
    "model.onnx": ("onnx/model_qint8_arm64.onnx", "d463c9b1c29f3202d510e2836265d60f9e6e6dd518c5930ba865700646489bd4"),
    "tokenizer.json": ("tokenizer.json", "a6dd38d692ac1caa6d5dbc195d92f1f978b5c74ec60e02ed15fdf04404742fe3"),
}


def main(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name, (path, digest) in FILES.items():
        out = target / name
        if out.exists() and hashlib.sha256(out.read_bytes()).hexdigest() == digest:
            continue
        r = httpx.get(f"https://huggingface.co/{REPO}/resolve/{REVISION}/{path}", follow_redirects=True, timeout=120)
        r.raise_for_status()
        if hashlib.sha256(r.content).hexdigest() != digest:
            raise SystemExit(f"{name}: 해시가 달라요. 모델 파일이 바뀌었는지 확인하세요.")
        out.write_bytes(r.content)
        print(f"{name}: {len(r.content) / 1e6:.0f}MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "models" / "mindmap")
