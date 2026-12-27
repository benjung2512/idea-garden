"""Define 나머지 → Develop → Deliver 흐름."""
import pytest
from sqlalchemy import select

from app.api.develop import group_solutions
from app.core.db import get_db
from app.llm.client import AllProvidersFailed
from app.models import QuestionLog, Solution
from tests.helpers import cluster, grow


@pytest.fixture
def two_clusters(client, auth):
    """한 주제(통학) 안에서 발산한 카드를 두 묶음으로 수렴."""
    idea_id, ids = grow(client, auth, [
        "통학이 힘들다",
        "버스가 언제 올지 몰라 추운 데서 기다린다",
        "정류장에 앉을 곳이 없다",
        "통학하느라 과제 마감일을 자꾸 잊는다",
    ])
    a = cluster(client, auth, idea_id, "대중교통 대기", ids[1:3], "버스를 기다리는 시간이 춥고 불안하다")
    b = cluster(client, auth, idea_id, "마감 놓침", ids[3:], "해야 할 일을 자꾸 잊는다")
    # 5Whys 두 번 답해 두기
    for i in range(2):
        q = client.post(f"/api/clusters/{a}/fivewhys/next", headers=auth).json()["question"]
        client.post(f"/api/questions/{q['id']}/answer", json={"answer_text": f"수업에 늦을까 봐 {i}"}, headers=auth)
    return a, b


def test_paradox_and_link(client, auth, two_clusters):
    a, b = two_clusters
    q1 = client.post(f"/api/clusters/{a}/paradox", headers=auth).json()
    q2 = client.post(f"/api/clusters/{a}/paradox", headers=auth).json()
    assert q1["question_type"] == "paradox" and q1["question_text"] != q2["question_text"]
    assert len(client.get(f"/api/clusters/{a}/paradox", headers=auth).json()) == 2

    r = client.post("/api/links", json={"cluster_ids": [a]}, headers=auth)
    assert r.status_code == 422  # 두 개 이상
    link = client.post("/api/links", json={"cluster_ids": [b, a]}, headers=auth).json()
    assert link["question_type"] == "link" and link["target_type"] == "cluster_set"
    db = next(get_db())
    log = db.get(QuestionLog, link["id"])
    assert f"cluster_ids={sorted([a, b])}" in log.context_summary
    assert "수업에 늦을까 봐" not in log.context_summary  # 링크엔 카드만
    db.close()
    assert len(client.get("/api/links", headers=auth).json()) == 1


def test_evaluation_user_first_then_ai(client, auth, two_clusters):
    a, _ = two_clusters
    rows = client.get(f"/api/clusters/{a}/evaluation", headers=auth).json()
    assert [r["criterion"] for r in rows] == ["frequency", "severity", "alternative", "vision_fit", "evidence"]
    assert client.post(f"/api/clusters/{a}/evaluation/ai", headers=auth).status_code == 400

    client.put(f"/api/clusters/{a}/evaluation", json={"scores": {"frequency": 5, "severity": 3}}, headers=auth)
    assert client.post(f"/api/clusters/{a}/evaluation/ai", headers=auth).status_code == 400
    assert client.put(f"/api/clusters/{a}/evaluation", json={"scores": {"severity": 9}}, headers=auth).status_code == 400

    client.put(f"/api/clusters/{a}/evaluation",
               json={"scores": {"alternative": 4, "vision_fit": 2, "evidence": 4}}, headers=auth)
    rows = client.post(f"/api/clusters/{a}/evaluation/ai", headers=auth).json()
    assert all(r["ai_score"] == 3 and r["ai_reason"] for r in rows)
    assert rows[0]["user_score"] == 5

    db = next(get_db())
    log = db.scalars(select(QuestionLog).where(QuestionLog.question_type == "evaluate")).one()
    assert log.question_text == "" and "5점" not in log.context_summary  # AI엔 사용자 점수를 안 보냄
    db.close()


def test_definition_versions_and_source(client, auth, two_clusters):
    a, _ = two_clusters
    assert client.get(f"/api/clusters/{a}/definition", headers=auth).json()["latest"] is None
    draft = client.post(f"/api/clusters/{a}/definition/draft", headers=auth).json()
    assert draft["hmw_text"].startswith("어떻게 하면") and draft["draft_log_id"]

    d1 = client.post(f"/api/clusters/{a}/definition", json=draft, headers=auth).json()
    assert d1["version"] == 1 and d1["source"] == "ai"
    edited = {**draft, "who": "아침 9시 수업이 있는 통학생"}
    d2 = client.post(f"/api/clusters/{a}/definition", json=edited, headers=auth).json()
    assert d2["version"] == 2 and d2["source"] == "edited"
    own = {"who": "나", "need": "덜 기다리는 것", "insight": "늦을까 봐", "hmw_text": "어떻게 하면?"}
    d3 = client.post(f"/api/clusters/{a}/definition", json=own, headers=auth).json()
    assert d3["source"] == "user"

    st = client.get(f"/api/clusters/{a}/definition", headers=auth).json()
    assert st["latest"]["version"] == 3 and len(st["versions"]) == 3
    defs = client.get("/api/definitions", headers=auth).json()
    assert [d["id"] for d in defs] == [d3["id"]]
    # 문제 정의가 있는 묶음은 지울 수 없다
    assert client.delete(f"/api/clusters/{a}", headers=auth).status_code == 400


@pytest.fixture
def definition(client, auth, two_clusters):
    a, _ = two_clusters
    draft = client.post(f"/api/clusters/{a}/definition/draft", headers=auth).json()
    return client.post(f"/api/clusters/{a}/definition", json=draft, headers=auth).json()["id"]


def test_develop_scamper_and_solutions(client, auth, definition):
    d = definition
    s1 = client.post(f"/api/definitions/{d}/solutions", json={"text": "버스 도착 3분 전 진동 알림"}, headers=auth).json()
    assert s1["scamper_type"] is None

    cards = client.post(f"/api/definitions/{d}/scamper", json={"count": 4}, headers=auth).json()
    assert len(cards) == 4 and len({c["raw_output"]["type"] for c in cards}) == 4
    more = client.post(f"/api/definitions/{d}/scamper", json={"count": 3}, headers=auth).json()
    # 아직 안 받은 유형부터: 7종을 모두 한 번씩
    assert {c["raw_output"]["type"] for c in cards + more} == {
        "substitute", "combine", "adapt", "modify", "put_to_other_use", "eliminate", "reverse"}

    card = cards[0]
    s2 = client.post(f"/api/definitions/{d}/solutions",
                     json={"text": "정류장 옆 가게에서 기다리기", "question_log_id": card["id"]}, headers=auth).json()
    assert s2["scamper_type"] == card["raw_output"]["type"]
    sc = client.get(f"/api/definitions/{d}/scamper", headers=auth).json()
    assert next(x for x in sc if x["id"] == card["id"])["answer_text"] == "정류장 옆 가게에서 기다리기"

    client.patch(f"/api/solutions/{s1['id']}", json={"text": "버스 도착 3분 전 진동 알림 (수정)"}, headers=auth)
    assert len(client.get(f"/api/definitions/{d}/solutions", headers=auth).json()) == 2


def test_scamper_falls_back_to_fixed_map(client, auth, definition, monkeypatch):
    state = client.app.state.app_state

    async def boom(*a, **k):
        raise AllProvidersFailed(["테스트"])

    monkeypatch.setattr(state.llm, "generate", boom)
    cards = client.post(f"/api/definitions/{definition}/scamper", json={"count": 3}, headers=auth).json()
    spec = state.prompts.get("scamper")
    for c in cards:
        assert c["model_provider"] == "fixed"
        assert c["question_text"] == spec.fixed_map[c["raw_output"]["type"]]


def test_widen_questions_made_once_and_linked(client, auth, definition):
    from app.services.questions import WIDEN_KEYS

    qs = client.post(f"/api/definitions/{definition}/widen", headers=auth).json()
    assert [q["raw_output"]["type"] for q in qs] == list(WIDEN_KEYS)
    assert all(q["question_type"] == "widen" and q["model_provider"] != "fixed" for q in qs)
    # 두 번째 부르면 새로 만들지 않고 저장된 것을 준다
    again = client.post(f"/api/definitions/{definition}/widen", headers=auth).json()
    assert [q["id"] for q in again] == [q["id"] for q in qs]
    # 질문에 답해 심은 해결책은 그 질문과 이어지고, SCAMPER 유형은 붙지 않는다
    s = client.post(f"/api/definitions/{definition}/solutions",
                    json={"text": "편의점 계산대 옆 안주 추천 카드", "question_log_id": qs[0]["id"]}, headers=auth).json()
    assert s["question_log_id"] == qs[0]["id"] and s["scamper_type"] is None


def test_widen_counts_once_toward_daily_limit(client, auth, definition):
    from app.core.limits import questions_today
    from app.core.db import get_db

    db = next(get_db())
    from sqlalchemy import select
    from app.models import User

    try:
        uid = db.scalar(select(User.id).where(User.nickname == "윤수"))
        before = questions_today(db, uid)
        client.post(f"/api/definitions/{definition}/widen", headers=auth)
        assert questions_today(db, uid) - before == 1
    finally:
        # 세션을 닫지 않으면 PostgreSQL에서 열린 트랜잭션이 테이블을 잡고 있어 정리(drop_all)가 멈춘다
        db.close()


def test_widen_falls_back_to_fixed_map(client, auth, definition, monkeypatch):
    state = client.app.state.app_state

    async def boom(*a, **k):
        raise AllProvidersFailed(["테스트"])

    monkeypatch.setattr(state.llm, "generate", boom)
    qs = client.post(f"/api/definitions/{definition}/widen", headers=auth).json()
    spec = state.prompts.get("widen")
    assert len(qs) == 10
    for q in qs:
        assert q["model_provider"] == "fixed"
        assert q["question_text"] == spec.fixed_map[q["raw_output"]["type"]]


def _nudge(client, auth, d):
    return client.post(f"/api/definitions/{d}/nudge", headers=auth)


def test_nudge_follows_own_solutions_and_sometimes_goes_far(client, auth, definition):
    # 적은 해결책이 없으면 이을 방향이 없다
    assert _nudge(client, auth, definition).status_code == 400
    client.post(f"/api/definitions/{definition}/solutions", json={"text": "버스 도착 3분 전 진동 알림"}, headers=auth)
    qs = [_nudge(client, auth, definition).json() for _ in range(8)]
    assert [q["raw_output"]["kind"] for q in qs] == ["follow", "follow", "follow", "far"] * 2
    assert len({q["question_text"] for q in qs}) == 8

    db = next(get_db())
    try:
        log = db.get(QuestionLog, qs[0]["id"])
        assert "버스 도착 3분 전 진동 알림" in log.context_summary and log.stage == "develop"
    finally:
        db.close()

    s = client.post(f"/api/definitions/{definition}/solutions",
                    json={"text": "알림을 가족에게도 보내기", "question_log_id": qs[0]["id"]}, headers=auth).json()
    assert s["question_log_id"] == qs[0]["id"] and s["scamper_type"] is None


def test_nudge_falls_back_to_fixed_questions(client, auth, definition, monkeypatch):
    state = client.app.state.app_state

    async def boom(*a, **k):
        raise AllProvidersFailed(["테스트"])

    monkeypatch.setattr(state.llm, "generate", boom)
    client.post(f"/api/definitions/{definition}/solutions", json={"text": "진동 알림"}, headers=auth)
    qs = [_nudge(client, auth, definition).json() for _ in range(4)]
    follow = state.prompts.get("nudge").fixed_questions
    assert all(q["question_text"] in follow for q in qs[:3]) and len({q["question_text"] for q in qs[:3]}) == 3
    assert qs[3]["question_text"] in state.prompts.get("widen").fixed_map.values()


def test_group_solutions_unit():
    def s(i, v):
        return Solution(id=i, definition_id=1, user_id=1, text=str(i), embedding=v)

    sols = [s(1, [1, 0, 0]), s(2, [0.99, 0.1, 0]), s(3, [0, 1, 0]), s(4, [0, 0.98, 0.1]), s(5, None)]
    group_solutions(sols, 0.9)
    assert [x.group_id for x in sols] == [1, 1, 3, 3, 5]


def test_group_endpoint(client, auth, definition):
    d = definition
    for t in ["버스 도착 알림", "버스 도착 알림!", "정류장 의자 설치"]:
        client.post(f"/api/definitions/{d}/solutions", json={"text": t}, headers=auth)
    groups = client.post(f"/api/definitions/{d}/solutions/group", headers=auth).json()
    sizes = sorted(len(g["solutions"]) for g in groups)
    assert sizes == [1, 2]


def test_deliver_nuf_assumptions_card(client, auth, definition):
    d = definition
    s1 = client.post(f"/api/definitions/{d}/solutions", json={"text": "버스 도착 3분 전 진동 알림"}, headers=auth).json()
    s2 = client.post(f"/api/definitions/{d}/solutions", json={"text": "정류장 온열 의자"}, headers=auth).json()

    r = client.put(f"/api/solutions/{s1['id']}/score", json={"new": 3, "useful": 5}, headers=auth).json()
    assert r["total"] is None
    r = client.put(f"/api/solutions/{s1['id']}/score", json={"feasible": 4}, headers=auth).json()
    assert r["total"] == 12
    assert client.put(f"/api/solutions/{s1['id']}/score", json={"new": 6}, headers=auth).status_code == 422

    r = client.post(f"/api/solutions/{s1['id']}/assumptions/ai", headers=auth).json()
    assert len(r["assumptions"]) == 3 and all(a["source"] == "ai" for a in r["assumptions"])
    again = client.post(f"/api/solutions/{s1['id']}/assumptions/ai", headers=auth).json()
    assert len(again["assumptions"]) == 3  # 같은 문장은 중복으로 안 붙음
    items = again["assumptions"]
    items[0]["checked"] = True
    items.append({"text": "통학생은 진동을 느낄 수 있게 폰을 들고 있다", "checked": False, "source": "user"})
    r = client.put(f"/api/solutions/{s1['id']}/score", json={"assumptions": items}, headers=auth).json()
    assert r["assumptions"][0]["checked"] and len(r["assumptions"]) == 4 and r["total"] == 12

    scores = client.get(f"/api/definitions/{d}/scores", headers=auth).json()
    assert {x["solution_id"]: x["total"] for x in scores} == {s1["id"]: 12, s2["id"]: None}

    assert client.post(f"/api/definitions/{d}/cards/draft", json={"solution_ids": []}, headers=auth).status_code == 400
    draft = client.post(f"/api/definitions/{d}/cards/draft", json={"solution_ids": [s1["id"]]}, headers=auth).json()
    c1 = client.post(f"/api/definitions/{d}/cards", json={
        "sentence": draft["sentence"], "solution_ids": [s1["id"]], "draft_log_id": draft["draft_log_id"],
        "style": {"theme": "forest", "emoji": "🚌"}}, headers=auth).json()
    assert c1["source"] == "ai" and c1["version"] == 1 and c1["style"]["emoji"] == "🚌"
    c2 = client.post(f"/api/definitions/{d}/cards", json={
        "sentence": "기다림이 불안하지 않은 아침", "solution_ids": [s1["id"]], "draft_log_id": draft["draft_log_id"]},
        headers=auth).json()
    assert c2["source"] == "edited" and c2["version"] == 2
    gallery = client.get("/api/one-line-cards", headers=auth).json()
    assert [c["id"] for c in gallery] == [c2["id"]]

    # 하루 질문 한도에는 구조화 로그(평가·초안·가정·카드)를 세지 않는다
    from app.core.limits import questions_today
    db = next(get_db())
    n = questions_today(db, 1)
    total = db.scalars(select(QuestionLog)).all()
    assert n == sum(1 for q in total if q.question_text)
    db.close()


def test_other_user_cannot_access_definition(client, auth, definition):
    other = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "남", "consent_ai_transfer": True}).json()
    h = {"Authorization": f"Bearer {other['token']}"}
    assert client.get(f"/api/definitions/{definition}/solutions", headers=h).status_code == 404
    assert client.post(f"/api/definitions/{definition}/scamper", json={}, headers=h).status_code == 404
    assert client.post(f"/api/definitions/{definition}/nudge", headers=h).status_code == 404


def test_discover_openers_random_first_question(client, auth):
    """갈래의 첫 질문은 AI 없이 여는 질문 후보 중 하나, 두 번째부터는 평소대로."""
    from tests.helpers import grow

    idea_id, _ = grow(client, auth, ["와인 고를 때 뭘 사야 할지 모르겠다"])
    openers = [
        "이 아이디어가 떠오른 순간, 무슨 일이 있었어요?",
        "이 불편함, 왜 생기는 것 같아요? 짐작이라도 괜찮아요.",
        "이게 잘 될 것 같다고 느낀 이유를 한 줄로 적어 볼래요?",
    ]
    q1 = client.post(f"/api/ideas/{idea_id}/discover", json={"lens": "assumption"}, headers=auth).json()
    assert q1["question_text"] in openers and q1["model_provider"] == "fixed"
    q2 = client.post(f"/api/ideas/{idea_id}/discover", json={"lens": "assumption"}, headers=auth).json()
    assert q2["question_text"] not in openers
    v = client.post(f"/api/ideas/{idea_id}/discover", json={"lens": "verify"}, headers=auth).json()
    assert "밖에서 확인" in v["question_text"]
