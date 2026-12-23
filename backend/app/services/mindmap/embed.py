"""마인드맵용 작은 로컬 임베딩 (KoEn-E5-Tiny, 8비트 ONNX, 37MB, Apache-2.0).

메모리 512MB인 서버에서도 돌고, 파일 내용이 서버 밖으로 나가지 않는다.
여기서 만든 벡터는 묶는 데만 쓰고 저장하지 않으므로 카드 임베딩(e5·Gemini)과 섞이지 않는다.
모델 파일이 없으면(로컬 개발·테스트) 글자 겹침 벡터로 대신한다.
"""
import logging
import threading
from pathlib import Path

import numpy as np

from app.ml.embedder import FakeEmbedder

log = logging.getLogger(__name__)
MAX_TOKENS = 96  # 조각 앞부분이면 주제를 알기에 충분하다
BATCH = 8


class MapEmbedder:
    def __init__(self, model_dir: Path | None):
        self.dir = model_dir
        self._session = None
        self._tokenizer = None
        self._lock = threading.Lock()  # CPU가 작아 한 번에 한 파일씩

    @property
    def available(self) -> bool:
        return self.dir is not None and (self.dir / "model.onnx").exists()

    def _load(self):
        import onnxruntime as ort  # 처음 쓸 때만 올린다
        from tokenizers import Tokenizer

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.enable_cpu_mem_arena = False  # 쓰고 난 메모리를 붙잡지 않게
        self._tokenizer = Tokenizer.from_file(str(self.dir / "tokenizer.json"))
        self._tokenizer.no_padding()
        self._session = ort.InferenceSession(str(self.dir / "model.onnx"), opts, providers=["CPUExecutionProvider"])

    def embed(self, texts: list[str]) -> np.ndarray:
        if not self.available:
            log.warning("마인드맵 임베딩 모델이 없어 글자 겹침으로 대신함 (scripts/fetch_mindmap_model.py)")
            return np.asarray(FakeEmbedder().embed(texts), dtype=np.float32)
        with self._lock:
            if self._session is None:
                self._load()
            out = []
            for i in range(0, len(texts), BATCH):
                rows = [e.ids[:MAX_TOKENS] for e in self._tokenizer.encode_batch([f"query: {t}" for t in texts[i : i + BATCH]])]
                width = max(map(len, rows))
                ids = np.array([r + [0] * (width - len(r)) for r in rows], dtype=np.int64)
                mask = np.array([[1] * len(r) + [0] * (width - len(r)) for r in rows], dtype=np.int64)
                hidden = self._session.run(
                    None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
                )[0]
                out.append((hidden * mask[..., None]).sum(1) / mask.sum(1, keepdims=True))
        v = np.vstack(out)
        return v / np.linalg.norm(v, axis=1, keepdims=True)
