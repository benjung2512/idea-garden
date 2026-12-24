"""변환 작업 관리. 서버 메모리에만 두고(파일·글을 DB에 남기지 않는다) 한 번에 하나씩 돌린다.

폰 화면이 꺼지거나 연결이 끊겨도 이어지도록, 올리면 작업 번호를 주고 앱이 상태를 물어보게 한다.
서버가 한 프로세스로 돈다는 전제다. 여러 개로 늘리면 작업 저장소를 밖으로 빼야 한다.
"""
import json
import logging
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import BACKEND_DIR

log = logging.getLogger("extract")
KEEP_SEC = 3600
TIMEOUT_SEC = 30 * 60
FAILED = "파일을 읽지 못했어요. 잠시 뒤 다시 해 주세요."


@dataclass
class Job:
    user_id: int
    kind: str
    name: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "waiting"  # waiting | running | done | failed
    progress: float = 0.0
    result: dict | None = None
    error: str | None = None
    finished_at: float | None = None


class JobRunner:
    def __init__(self, model_dir: Path):
        self.model_dir = model_dir
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._turn = threading.Lock()  # 메모리를 아끼려고 한 번에 하나만

    def can(self, kind: str) -> bool:
        need = {"audio": "speech/sense-voice.onnx", "handwriting": "handwriting/rec.onnx"}.get(kind)
        return need is None or (self.model_dir / need).exists()

    def busy(self, user_id: int) -> bool:
        with self._lock:
            return any(j.user_id == user_id and j.finished_at is None for j in self._jobs.values())

    def start(self, job: Job, path: Path) -> Job:
        """path가 든 폴더는 끝나면 통째로 지운다."""
        with self._lock:
            old = time.time() - KEEP_SEC
            self._jobs = {k: j for k, j in self._jobs.items() if j.finished_at is None or j.finished_at > old}
            self._jobs[job.id] = job
        threading.Thread(target=self._run, args=(job, path), daemon=True).start()
        return job

    def get(self, job_id: str, user_id: int) -> Job | None:
        with self._lock:
            j = self._jobs.get(job_id)
        return j if j and j.user_id == user_id else None

    def drop(self, job: Job) -> None:
        with self._lock:
            self._jobs.pop(job.id, None)

    def _run(self, job: Job, path: Path) -> None:
        try:
            with self._turn:
                job.status = "running"
                self._work(job, path)
        except Exception:  # noqa: BLE001
            log.exception("변환 실패")
            job.error = FAILED
        finally:
            shutil.rmtree(path.parent, ignore_errors=True)
            job.finished_at = time.time()
            job.status = "failed" if job.error or job.result is None else "done"
            job.error = job.error or (None if job.result else FAILED)

    def _work(self, job: Job, path: Path) -> None:
        cmd = [sys.executable, "-m", "app.services.extract.worker", job.kind, str(path), str(self.model_dir)]
        with subprocess.Popen(cmd, cwd=BACKEND_DIR, stdout=subprocess.PIPE, text=True, encoding="utf-8") as p:
            timer = threading.Timer(TIMEOUT_SEC, p.kill)
            timer.start()
            try:
                for line in p.stdout:
                    msg = json.loads(line)
                    if "progress" in msg:
                        job.progress = msg["progress"]
                    elif "error" in msg:
                        job.error = msg["error"]
                    else:
                        job.result = msg
            finally:
                timer.cancel()
        if p.returncode:
            log.warning("변환 프로세스가 %s로 끝남 (%s)", p.returncode, job.kind)
