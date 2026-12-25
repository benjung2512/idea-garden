"""Render DB의 기록을 지금 서버(Oracle) DB로 옮긴다.

실행 (서버의 app 컨테이너 안, backend/ 에서):
  echo "$RENDER_DATABASE_URL" | python -m scripts.copy_from_render [--force]

- 원본(Render)은 읽기만 한다.
- 대상 DB의 표를 비운 뒤 원본 행을 그대로 넣는다(id 유지). 대상에 이미 사용자가 있으면 --force 없이는 멈춘다.
- Render(Gemini 임베딩)와 여기(e5)는 벡터 공간이 달라서 embedding 열은 옮기지 않고 여기서 다시 계산한다.
- 원본 주소는 표준 입력으로만 받는다 (명령줄·로그에 남지 않게).
"""
import argparse
import sys

from sqlalchemy import Table, create_engine, func, select, text

import app.models  # noqa: F401  표 정의를 등록한다
from app.core.config import Settings, get_settings
from app.core.db import Base, get_engine
from app.deps import build_state
from app.models import FeedItem, ProblemCard, Solution, User

# 다시 계산할 임베딩: (모델, 글 열)
REEMBED = [(ProblemCard, "text"), (Solution, "text"), (FeedItem, "problem")]
BATCH = 500


def copy_table(src, dst, table: Table) -> int:
    src_cols = set(src.execute(select(table).limit(0)).keys())
    cols = [c for c in table.columns if c.name in src_cols and c.name != "embedding"]
    n = 0
    pk = list(table.primary_key.columns)
    result = src.execution_options(stream_results=True).execute(select(*cols).order_by(*pk))
    while rows := result.fetchmany(BATCH):
        dst.execute(table.insert(), [dict(r._mapping) for r in rows])
        n += len(rows)
    return n


def reset_sequences(dst) -> None:
    for table in Base.metadata.sorted_tables:
        if "id" in table.c and table.c.id.autoincrement:
            dst.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                    f"COALESCE((SELECT MAX(id) FROM {table.name}), 0) + 1, false)"
                )
            )


def reembed(dst, settings) -> None:
    embedder = build_state(settings).embedder
    for model, col in REEMBED:
        t = model.__table__
        rows = dst.execute(select(t.c.id, t.c[col])).all()
        for i in range(0, len(rows), 64):
            chunk = rows[i : i + 64]
            vecs = embedder.embed([r[1] or "" for r in chunk])
            for r, v in zip(chunk, vecs):
                dst.execute(t.update().where(t.c.id == r[0]).values(embedding=v))
        print(f"  {t.name}: 임베딩 {len(rows)}개 다시 계산")


def verify(src_engine, dst_engine) -> bool:
    """옮긴 뒤 점검: 표별 행 수, 사용자(닉네임·초대 코드), 빈 임베딩."""
    ok = True
    with src_engine.connect() as src, dst_engine.connect() as dst:
        for t in Base.metadata.sorted_tables:
            a = src.scalar(select(func.count()).select_from(t))
            b = dst.scalar(select(func.count()).select_from(t))
            mark = "같음" if a == b else "다름"
            ok &= a == b
            print(f"  {t.name}: Render {a} / 여기 {b} ({mark})")
        u = User.__table__
        key = select(u.c.id, u.c.nickname, u.c.invite_code).order_by(u.c.id)
        same_users = src.execute(key).all() == dst.execute(key).all()
        ok &= same_users
        print(f"  로그인 정보(id·닉네임·초대 코드): {'모두 같음' if same_users else '다름'}")
        for model, _ in REEMBED:
            t = model.__table__
            n = dst.scalar(select(func.count()).select_from(t).where(t.c.embedding.is_(None)))
            ok &= n == 0
            print(f"  {t.name}: 빈 임베딩 {n}개")
    print("점검 통과" if ok else "점검 실패")
    return ok


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="대상에 사용자가 있어도 비우고 옮긴다")
    ap.add_argument("--verify", action="store_true", help="옮기지 않고 두 DB를 비교만 한다")
    args = ap.parse_args()

    source_url = sys.stdin.readline().strip()
    if not source_url:
        sys.exit("원본 DB 주소가 비어 있어요 (표준 입력으로 넘겨 주세요)")
    source_url = Settings(database_url=source_url).database_url  # postgres:// → psycopg 주소

    settings = get_settings()
    src_engine = create_engine(source_url)
    dst_engine = get_engine()

    if args.verify:
        sys.exit(0 if verify(src_engine, dst_engine) else 1)

    with dst_engine.connect() as dst:
        users = dst.scalar(select(func.count()).select_from(User))
    if users and not args.force:
        sys.exit(f"대상 DB에 이미 사용자 {users}명이 있어요. 덮어쓰려면 --force")

    tables = [t for t in Base.metadata.sorted_tables]
    with src_engine.connect() as src, dst_engine.begin() as dst:
        dst.execute(text("TRUNCATE " + ", ".join(t.name for t in tables) + " RESTART IDENTITY CASCADE"))
        # 자기 자신을 가리키는 표(마인드맵 가지의 parent_id 등)는 행 순서와 상관없이 넣을 수 있게
        # 이 트랜잭션 동안만 외래 키 검사를 끈다. 원본이 이미 맞는 데이터라 그대로 옮기면 된다.
        dst.execute(text("SET LOCAL session_replication_role = replica"))
        for t in tables:
            n = copy_table(src, dst, t)
            print(f"  {t.name}: {n}행")
        reset_sequences(dst)
        reembed(dst, settings)
    print("옮기기 끝")
    verify(src_engine, dst_engine)


if __name__ == "__main__":
    main()
