import json
from datetime import date

import pytest

from app.core.db import get_db
from app.llm.base import Provider, ProviderResult
from app.llm.client import LLMClient, ModelsConfig
from app.models import QuestionLog
from app.services import meeting as service
from tests.test_llm_client import PROMPT, Scripted, cfg

TALK = """민지: 첫 화면은 녹음 버튼 하나로 가자.
준호: 좋아, 그렇게 하자. 학생들은 월 3천 원이면 낼 거야.
민지: 홍보는 어떻게 하지? 일단 내가 금요일까지 동아리 목록 뽑아 올게.
준호: 결제 화면은 다음에 다시 보자."""


@pytest.fixture
def logs(client):
    db = next(get_db())
    yield lambda: db.query(QuestionLog).order_by(QuestionLog.id).all()
    db.close()


def make(client, auth, **body):
    return client.post("/api/meetings", json={"text": TALK, "held_on": "2026-12-30", "people": ["민지", "준호"], "told": True, **body}, headers=auth)


def of(m, kind):
    return [i for i in m["items"] if i["kind"] == kind]


def test_lines_keep_speaker():
    lines = service.to_lines(TALK)
    assert "준호: 학생들은 월 3천 원이면 낼 거야." in lines
    assert service.numbered(lines).startswith("[1] 민지: ")


def test_pick_drops_items_without_evidence():
    lines = service.to_lines(TALK)
    todo = next(i for i, s in enumerate(lines, 1) if "금요일" in s)
    items = [
        {"kind": "decided", "text": "없는 말", "lines": [], "who": "", "due_on": ""},
        {"kind": "decided", "text": "없는 번호", "lines": [999], "who": "", "due_on": ""},
        {"kind": "decided", "text": "번호가 참거짓", "lines": [True], "who": "", "due_on": ""},
        {"kind": "todo", "text": "동아리 목록 뽑기", "lines": [todo], "who": "민지", "due_on": "2027-01-01"},
        {"kind": "todo", "text": "동아리 목록 뽑기.", "lines": [todo], "who": "민지", "due_on": "2027-01-01"},
        {"kind": "todo", "text": "화면 그리기", "lines": [1], "who": "철수", "due_on": "2027-01-01"},
        *({"kind": "assumption", "text": f"가정 {n}", "lines": [1]} for n in range(5)),
    ]
    got = service.pick({"items": items}, lines, date(2026, 12, 30), ["민지", "준호"])
    assert [f.text for f in got] == ["동아리 목록 뽑기", "화면 그리기", "가정 0", "가정 1", "가정 2"]
    assert (got[0].who, got[0].due_on) == ("민지", date(2027, 1, 1))
    assert (got[1].who, got[1].due_on) == (None, None)  # 말하지 않은 담당자와 날짜는 비운다
    assert service.check({"items": items[:2]}, lines, date(2026, 12, 30), []) is not None
    assert service.check({"items": []}, lines, date(2026, 12, 30), []) is None


def test_whole_flow(client, auth, logs):
    r = make(client, auth)
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["mindmap_id"] and all(i["quote"] and i["status"] == "new" for i in m["items"])
    assert {i["kind"] for i in m["items"]} == {"decided", "open", "assumption", "todo"}
    # 회의에서 나온 말은 질문 기록에 남지 않는다
    assert logs() and all(q.raw_output is None and "민지" not in q.context_summary for q in logs())

    # 결론 확인: 하나를 옮기고 나머지는 그대로
    m = client.post(f"/api/meetings/{m['id']}/items", json={"kind": "decided", "text": "결제 화면은 다음에"}, headers=auth).json()
    mine = of(m, "decided")[-1]
    m = client.patch(f"/api/meeting-items/{mine['id']}", json={"kind": "open"}, headers=auth).json()
    m = client.post(f"/api/meetings/{m['id']}/confirm", headers=auth).json()
    assert all(i["status"] == "ok" for i in of(m, "decided") + of(m, "open"))
    assert of(m, "assumption")[0]["status"] == "new"

    # 가정 → 할 일. 두 번 눌러도 하나
    a = of(m, "assumption")[0]
    for _ in range(2):
        m = client.post(f"/api/meetings/{m['id']}/todos", json={"text": "확인하기", "item_id": a["id"]}, headers=auth).json()
    assert len(m["todos"]) == 1 and of(m, "assumption")[0]["status"] == "todo"

    # 할 일
    t = of(m, "todo")[0]
    m = client.post(f"/api/meetings/{m['id']}/todos", json={"text": t["text"], "who": "민지", "due_on": "2027-01-01", "item_id": t["id"]}, headers=auth).json()
    left = client.get("/api/todos/open", headers=auth).json()
    assert [x["todo"]["due_on"] for x in left] == ["2027-01-01", None]
    done = client.patch(f"/api/todos/{left[0]['todo']['id']}", json={"done": True}, headers=auth).json()
    assert done["done_at"] and done["who"] == "민지"
    client.delete(f"/api/todos/{left[1]['todo']['id']}", headers=auth)
    m = client.get(f"/api/meetings/{m['id']}", headers=auth).json()
    assert of(m, "assumption")[0]["status"] == "new"  # 다시 고를 수 있다
    assert client.get("/api/meetings", headers=auth).json()[0]["todos_left"] == 0


def test_open_item_goes_to_double_diamond(client, auth, logs):
    m = make(client, auth).json()
    item = of(m, "open")[0]
    assert client.post(f"/api/meeting-items/{of(m, 'decided')[0]['id']}/start", json={"to": "discover"}, headers=auth).status_code == 400
    assert client.post(f"/api/meeting-items/{item['id']}/start", json={"to": "develop"}, headers=auth).status_code == 400
    r = client.post(f"/api/meeting-items/{item['id']}/start", json={"to": "develop", "hmw_text": "어떻게 하면 동아리에 알릴 수 있을까?"}, headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["definition_id"]
    idea = r.json()["idea"]["id"]
    again = client.post(f"/api/meeting-items/{item['id']}/start", json={"to": "discover"}, headers=auth).json()
    assert again["idea"]["id"] == idea
    now = client.get(f"/api/meetings/{m['id']}", headers=auth).json()
    assert of(now, "open")[0]["status"] == "growing"

    # 회의에서 시작한 주제는 어느 단계에서도 무료 AI로 가지 않는다
    client.post(f"/api/ideas/{idea}/discover", json={"lens": "who"}, headers=auth)
    client.post(f"/api/ideas/{idea}/discover", json={"lens": "who"}, headers=auth)
    client.post(f"/api/definitions/{r.json()['definition_id']}/widen", headers=auth)
    notes = [q.route_reason for q in logs() if q.model_provider == "fake"]
    assert len(notes) >= 3 and all("meeting→" in n for n in notes)

    # 회의를 지우면 맵도 지워지고, 키우던 주제는 남는다
    assert client.delete(f"/api/meetings/{m['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/mindmaps/{m['mindmap_id']}", headers=auth).status_code == 404
    assert client.get(f"/api/ideas/{idea}", headers=auth).status_code == 200


def test_ordinary_idea_keeps_its_route(client, auth, logs):
    idea = client.post("/api/ideas", json={"raw_text": "버스가 늦는다"}, headers=auth).json()["id"]
    client.post(f"/api/ideas/{idea}/grow", headers=auth)
    for _ in range(2):
        client.post(f"/api/ideas/{idea}/discover", json={"lens": "who"}, headers=auth)
    assert not any("meeting" in q.route_reason for q in logs())


def test_without_ai_and_rules(client, auth, logs):
    m = make(client, auth, use_ai=False).json()
    assert m["items"] == [] and m["mindmap_id"] and m["title"] == "12월 30일 회의" and logs() == []
    assert make(client, auth, told=False).status_code == 400
    assert make(client, auth, text="  ").status_code == 400
    other = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "다른이", "consent_ai_transfer": True}).json()
    h = {"Authorization": f"Bearer {other['token']}"}
    assert client.get(f"/api/meetings/{m['id']}", headers=h).status_code == 404
    assert client.get("/api/meetings", headers=h).json() == []


def test_credit_out_blocks_ai_but_not_meeting(client, auth):
    llm = client.app.state.app_state.llm
    llm.spent_total = lambda _p: 4.2
    o = client.get("/api/meetings/options", headers=auth).json()
    assert (o["budget"]["level"], o["ai"]) == ("near", True)
    llm.spent_total = lambda _p: 5.0
    o = client.get("/api/meetings/options", headers=auth).json()
    assert (o["budget"]["level"], o["ai"]) == ("out", False)
    r = make(client, auth)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "no_credit"
    assert make(client, auth, use_ai=False).status_code == 200


def test_gemini_embedding_server_is_closed(client, auth):
    client.app.state.app_state.settings.embedder = "gemini"
    assert client.get("/api/meetings/options", headers=auth).json()["available"] is False
    assert make(client, auth).status_code == 503


def test_meeting_tiers_have_no_free_model(settings):
    real = ModelsConfig.load(settings.config_dir / "models.yaml")
    tier = "meeting_premium"
    while tier:
        assert {e["provider"] for e in real.tiers[tier]} == {"openai"}
        tier = real.downgrade.get(tier)


async def test_credit_stops_paid_calls_across_months():
    g, o = Scripted("gemini", []), Scripted("openai", [])
    llm = LLMClient({"gemini": g, "openai": o}, cfg(), 20.0, lambda _p: 0.0, credit_usd=5.0, spent_total=lambda _p: 5.01)
    assert llm.credit()[2] == "out"
    assert (await llm.generate(PROMPT, "cheap")).provider == "gemini"
    assert not llm._budget_ok()


def test_paid_but_unusable_answer_is_counted(client, auth, logs):
    class Bad(Provider):
        name = "openai"

        async def complete(self, model, prompt, json_schema):
            return ProviderResult(json.dumps({"title": "x"}), 1_000_000, 0)

    llm = client.app.state.app_state.llm
    llm.providers = {"openai": Bad()}
    llm.config.tiers["meeting"] = [{"provider": "openai", "model": "gpt-6-luna"}]
    r = make(client, auth)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "ai_failed"
    assert [q.question_type for q in logs()] == ["meeting_items_failed"]
    assert llm.credit()[0] == pytest.approx(0.2)  # 두 번 부른 값
