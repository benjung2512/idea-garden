"""Discover 현장 미션 · Deliver 가장 작은 테스트 · 떠오른 아이디어 출처."""
from datetime import datetime, timedelta, timezone

from app.core.db import get_db
from app.models import SolutionTest
from tests.helpers import cluster, grow


def _definition(client, auth):
    idea_id, ids = grow(client, auth, ["와인 입문자 소믈리에 추천 앱", "직원에게 묻는 게 귀찮다", "라벨로 골랐다"])
    cl = cluster(client, auth, idea_id, "묻기 부담", ids[1:], "물어보기 귀찮다")
    d = client.post(
        f"/api/clusters/{cl}/definition",
        json={"who": "와인 입문자", "need": "입맛에 맞는 와인", "insight": "묻기가 부담", "hmw_text": "어떻게 하면 ~?"},
        headers=auth,
    ).json()
    return idea_id, d["id"]


def test_spark_idea_keeps_origin(client, auth):
    idea_id, _ = grow(client, auth, ["와인 고르기 어렵다"])
    r = client.post(
        "/api/ideas",
        json={"raw_text": "CU 페어링 주류 추천", "origin_idea_id": idea_id, "origin_stage": "deliver"},
        headers=auth,
    ).json()
    assert r["origin_idea_id"] == idea_id and r["origin_stage"] == "deliver"
    assert r["origin_text"] == "와인 고르기 어렵다"
    assert r["growing_since"] is None  # 메인 기록으로만 쌓인다
    bad = client.post("/api/ideas", json={"raw_text": "x", "origin_idea_id": 9999}, headers=auth)
    assert bad.status_code == 404


def test_mission_done_becomes_verify_card(client, auth):
    idea_id, _ = grow(client, auth, ["와인 고르기 어렵다"])
    m = client.post(
        f"/api/ideas/{idea_id}/missions", json={"kind": "ask", "text": "친구 3명에게 와인 고르는 법 묻기"}, headers=auth
    ).json()
    assert m["status"] == "todo"
    assert [x["mission"]["id"] for x in client.get("/api/missions/open", headers=auth).json()] == [m["id"]]

    # 결과 없이 완료는 안 된다
    assert client.patch(f"/api/missions/{m['id']}", json={"status": "done"}, headers=auth).status_code == 400
    done = client.patch(
        f"/api/missions/{m['id']}", json={"status": "done", "result": "3명 중 2명이 직원에게 안 묻는다"}, headers=auth
    ).json()
    assert done["card_id"] and done["done_at"]
    cards = client.get(f"/api/ideas/{idea_id}/cards", headers=auth).json()
    card = next(c for c in cards if c["id"] == done["card_id"])
    assert card["text"] == "3명 중 2명이 직원에게 안 묻는다" and card["lens"] == "verify"
    assert client.get("/api/missions/open", headers=auth).json() == []
    # 다시 저장해도 카드는 하나
    again = client.patch(f"/api/missions/{m['id']}", json={"status": "done"}, headers=auth).json()
    assert again["card_id"] == done["card_id"]


def test_mission_needs_growing_idea(client, auth):
    idea = client.post("/api/ideas", json={"raw_text": "아직 안 키움"}, headers=auth).json()
    r = client.post(f"/api/ideas/{idea['id']}/missions", json={"kind": "search", "text": "검색"}, headers=auth)
    assert r.status_code == 400


def test_concrete_solution_types(client, auth):
    _, did = _definition(client, auth)
    s = client.post(
        f"/api/definitions/{did}/solutions",
        json={"text": "CU와 협업해 재고 정보 받기", "scamper_type": "concrete_partner"},
        headers=auth,
    ).json()
    assert s["scamper_type"] == "concrete_partner"


def test_smallest_test_and_due(client, auth):
    idea_id, did = _definition(client, auth)
    sid = client.post(f"/api/definitions/{did}/solutions", json={"text": "음식 → 근처 편의점 와인 추천"}, headers=auth).json()["id"]
    body = {
        "hypothesis": "근처 매장의 와인을 예측할 수 있다",
        "action": "마트 2곳 진열대를 찍고 친구에게 손으로 추천",
        "success_criterion": "추천 5병 중 4병 이상이 실제로 있다",
        "on_fail": "develop",
        "check_after_days": 3,
    }
    assert client.post(f"/api/solutions/{sid}/tests", json={**body, "on_fail": "deliver"}, headers=auth).status_code == 422
    t = client.post(f"/api/solutions/{sid}/tests", json=body, headers=auth).json()
    assert t["on_fail"] == "develop" and t["decision"] is None
    assert client.get("/api/tests/due", headers=auth).json() == []  # 아직 3일 안 됨

    db = next(get_db())
    row = db.get(SolutionTest, t["id"])
    row.due_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db.commit()
    db.close()
    due = client.get("/api/tests/due", headers=auth).json()
    assert len(due) == 1 and due[0]["idea_id"] == idea_id and due[0]["solution_text"].startswith("음식")

    # 결과 없이 판단 불가
    assert client.patch(f"/api/tests/{t['id']}", json={"decision": "keep"}, headers=auth).status_code == 400
    r = client.patch(
        f"/api/tests/{t['id']}", json={"result": "5병 중 2병", "learned": "편의점 재고가 자주 바뀐다", "decision": "modify"},
        headers=auth,
    ).json()
    assert r["decision"] == "modify" and r["decided_at"]
    assert client.get("/api/tests/due", headers=auth).json() == []
    assert len(client.get(f"/api/solutions/{sid}/tests", headers=auth).json()) == 1

    # 해결책을 지우면 테스트도 같이
    assert client.delete(f"/api/solutions/{sid}", headers=auth).status_code == 204
    db = next(get_db())
    assert db.get(SolutionTest, t["id"]) is None
    db.close()


def test_test_audience_met_quote(client, auth):
    """전달 질문 보강: 누구에게 몇 명, 기준 달성 여부, 기억에 남는 반응."""
    _, did = _definition(client, auth)
    sid = client.post(f"/api/definitions/{did}/solutions", json={"text": "편의점 페어링 추천"}, headers=auth).json()["id"]
    t = client.post(
        f"/api/solutions/{sid}/tests",
        json={
            "hypothesis": "입문자가 추천을 믿고 산다",
            "audience": "와인 동아리 신입 10명",
            "action": "종이 추천 카드 건네기",
            "success_criterion": "10명 중 4명 이상이 산다",
            "on_fail": "define",
        },
        headers=auth,
    ).json()
    assert t["audience"] == "와인 동아리 신입 10명" and t["met"] is None and t["quote"] is None
    assert client.patch(f"/api/tests/{t['id']}", json={"met": "maybe"}, headers=auth).status_code == 422
    r = client.patch(
        f"/api/tests/{t['id']}",
        json={"result": "10명 중 3명", "met": "no", "quote": "  가격이 먼저 보였으면 좋겠어요 "},
        headers=auth,
    ).json()
    assert r["met"] == "no" and r["quote"] == "가격이 먼저 보였으면 좋겠어요"
    # audience 없이도 만들 수 있다 (예전 화면 호환)
    t2 = client.post(
        f"/api/solutions/{sid}/tests",
        json={"hypothesis": "h", "action": "a", "success_criterion": "c", "on_fail": "develop"},
        headers=auth,
    ).json()
    assert t2["audience"] is None
