"""파일을 글로 바꾸기: 올리기(POST /extract) → 상태 묻기(GET /extract/{id}) → 글.

글은 사용자가 확인하고 고친 뒤 POST /mindmaps/from-text로 넘어간다. 파일도 글도 저장하지 않는다.
"""
import shutil
import tempfile
from pathlib import Path, PurePath

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from app.api.common import get_state
from app.core.security import current_user
from app.deps import AppState
from app.models import User
from app.schemas import ExtractOptions, ExtractOut
from app.services.extract import MAX_BYTES, MB, ExtractError, kind_of
from app.services.extract.jobs import Job

router = APIRouter(prefix="/extract", tags=["extract"])

NOT_YET = {
    "audio": "지금 서버에서는 음성을 읽을 수 없어요. 글, 문서, 사진은 넣을 수 있어요.",
    "handwriting": "지금 서버에서는 손글씨 사진을 읽을 수 없어요. 글과 문서는 넣을 수 있어요.",
}


def job_out(j: Job) -> ExtractOut:
    r = j.result or {}
    # 스캔·필기 앱 PDF는 손글씨로 읽었으므로 화면에서도 손글씨로 다룬다
    kind = "handwriting" if r.get("scanned") else j.kind
    return ExtractOut(
        id=j.id, kind=kind, file_name=j.name, status=j.status, progress=j.progress, error=j.error,
        text=r.get("text"), unsure=r.get("unsure", []), note=r.get("note"),
    )


@router.get("/options", response_model=ExtractOptions)
def options(user: User = Depends(current_user), state: AppState = Depends(get_state)):
    return ExtractOptions(audio=state.extract.can("audio"), handwriting=state.extract.can("handwriting"))


@router.post("", response_model=ExtractOut, status_code=202)
async def upload(name: str, request: Request, user: User = Depends(current_user), state: AppState = Depends(get_state)):
    """본문은 파일 그대로(multipart 아님). 받으면서 크기를 세어, 너무 크면 바로 끊는다."""
    name = PurePath(name.replace("\\", "/")).name[:200]
    try:
        kind = kind_of(name)
    except ExtractError as e:
        raise HTTPException(415, str(e)) from e
    if not state.extract.can(kind):
        raise HTTPException(503, NOT_YET[kind])
    if state.extract.busy(user.id):
        raise HTTPException(409, "앞서 넣은 파일을 아직 읽고 있어요. 끝나면 다시 넣어 주세요.")
    limit = MAX_BYTES[kind]
    folder = Path(tempfile.mkdtemp(prefix="extract-"))
    try:
        path = folder / f"in{PurePath(name).suffix.lower()}"
        size = 0
        with path.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"파일이 너무 커요. {limit // MB}MB까지 넣을 수 있어요.")
                await run_in_threadpool(f.write, chunk)
        if not size:
            raise HTTPException(400, "빈 파일이에요.")
        return job_out(state.extract.start(Job(user_id=user.id, kind=kind, name=name), path))
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise


@router.get("/{job_id}", response_model=ExtractOut)
def status(job_id: str, user: User = Depends(current_user), state: AppState = Depends(get_state)):
    j = state.extract.get(job_id, user.id)
    if j is None:
        raise HTTPException(404, "읽던 파일을 찾을 수 없어요. 다시 넣어 주세요.")
    return job_out(j)


@router.delete("/{job_id}", status_code=204)
def forget(job_id: str, user: User = Depends(current_user), state: AppState = Depends(get_state)):
    """글을 받아 간 뒤 서버 메모리에서 바로 지운다."""
    j = state.extract.get(job_id, user.id)
    if j is not None and j.finished_at is not None:
        state.extract.drop(j)
