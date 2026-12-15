import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import Base, init_engine


@pytest.fixture
def settings(tmp_path):
    # TEST_DATABASE_URL을 주면 실제 PostgreSQL(pgvector)로도 같은 테스트를 돌릴 수 있다.
    url = os.environ.get("TEST_DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    return Settings(
        database_url=url,
        llm_mode="fake",
        embedder="fake",
        invite_codes="TEST",
        secret_key="test",
        daily_ai_question_limit=50,
        _env_file=None,
    )


@pytest.fixture
def client(settings):
    from app.main import create_app

    engine = init_engine(settings.database_url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    app = create_app(settings)
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(engine)


@pytest.fixture
def auth(client):
    r = client.post(
        "/api/auth/login",
        json={"invite_code": "TEST", "nickname": "윤수", "consent_ai_transfer": True},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}
