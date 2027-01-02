import json
from datetime import date

import pytest

from app.core.db import get_db
from app.llm.base import Provider, ProviderResult
from app.llm.client import LLMClient, ModelsConfig
from app.models import Cluster, Meeting, MeetingItem, ProblemDefinition, QuestionLog
from app.services import decks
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
    """회의를 넣고, 뒤에서 도는 정리까지 끝난 모습"""
    r = post(client, auth, **body)
    return client.get(f"/api/meetings/{r.json()['id']}", headers=auth) if r.status_code == 200 else r


def post(client, auth, **body):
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
    assert m["mindmap_id"] and all(i["quote"] and i["status"] == ("todo" if i["kind"] == "todo" else "new") for i in m["items"])
    assert {i["kind"] for i in m["items"]} == {"decided", "open", "assumption", "todo"}
    # 회의에서 나온 말은 질문 기록에 남지 않는다
    assert logs() and all(q.raw_output is None and "민지" not in q.context_summary for q in logs())

    # 결론 확인: 하나를 옮기고 나머지는 그대로
    m = client.post(f"/api/meetings/{m['id']}/items", json={"kind": "decided", "text": "결제 화면은 다음에"}, headers=auth).json()
    mine = of(m, "decided")[-1]
    m = client.patch(f"/api/meeting-items/{mine['id']}", json={"kind": "open"}, headers=auth).json()
    assert "결제 화면은 다음에" in [i["text"] for i in of(m, "open")]

    # 가정 → 할 일. 두 번 눌러도 하나
    a = of(m, "assumption")[0]
    for _ in range(2):
        m = client.post(f"/api/meetings/{m['id']}/todos", json={"text": "확인하기", "item_id": a["id"]}, headers=auth).json()
    assert len(m["todos"]) == 2 and of(m, "assumption")[0]["status"] == "todo"

    # 회의에서 말한 할 일은 이미 들어 있다
    t = next(t for t in m["todos"] if t["item_id"] == of(m, "todo")[0]["id"])
    client.patch(f"/api/todos/{t['id']}", json={"who": "민지", "due_on": "2027-01-01"}, headers=auth)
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
    assert r.json()["state"] == "failed" and r.json()["items"] == []
    m = client.post(f"/api/meetings/{r.json()['id']}/by-hand", headers=auth).json()  # 직접 적을 수 있다
    assert m["state"] == "ready"
    assert [q.question_type for q in logs() if q.target_type == "meeting"] == ["meeting_items_failed"]
    assert sum(q.cost_estimate for q in logs() if q.target_type == "meeting") == pytest.approx(0.2)  # 두 번 부른 값


def test_next_meeting_picks_up_what_was_left(client, auth):
    first = make(client, auth, use_ai=False, title="첫 회의").json()
    url = f"/api/meetings/{first['id']}"
    for text in ("홍보 방법", "가격", "로고", "이름"):
        first = client.post(f"{url}/items", json={"kind": "open", "text": text}, headers=auth).json()
    promo, price, logo, name = of(first, "open")
    client.post(f"{url}/todos", json={"text": "정하기: 가격", "item_id": price["id"]}, headers=auth)
    client.post(f"{url}/todos", json={"text": "동아리 목록", "who": "민지"}, headers=auth)
    idea = client.post(f"/api/meeting-items/{logo['id']}/start", json={"to": "discover"}, headers=auth).json()["idea"]["id"]
    left = client.get(f"{url}/leftovers", headers=auth).json()
    assert len(left["opens"]) == 4 and [t["todo"]["text"] for t in left["todos"]] == ["동아리 목록"]

    second = make(client, auth, prev_id=first["id"], title="둘째 회의", held_on="2027-01-06").json()
    say = lambda **b: client.post(f"/api/meetings/{second['id']}/carry", json=b, headers=auth)  # noqa: E731
    assert len(second["before"]["opens"]) == 4
    assert say(item_id=promo["id"], to="decided").status_code == 400  # 무엇으로 정했는지 있어야 한다
    ai = of(second, "decided")[0]
    assert say(item_id=promo["id"], to="decided", match_id=ai["id"]).status_code == 200
    assert say(item_id=promo["id"], to="closed").status_code == 409  # 두 번 답하지 않는다
    say(item_id=price["id"], to="open")
    say(item_id=logo["id"], to="open")
    m = say(item_id=name["id"], to="closed").json()
    assert m["before"]["opens"] == []
    assert [(a["was"], a["result"]) for a in sorted(m["before"]["answered"], key=lambda a: a["was"])] == [
        ("가격", "open"), ("로고", "open"), ("이름", "closed"), ("홍보 방법", "decided")]
    carried = [i for i in of(m, "open") if i["from_item_id"] == logo["id"]][0]
    assert (carried["status"], carried["idea_id"]) == ("growing", idea)
    assert next(x for x in client.get("/api/meetings", headers=auth).json() if x["id"] == first["id"])["open"] == 0

    # 끝낸 할 일은 이번 회의에 끝낸 것으로 보인다
    t = m["before"]["todos"][0]["todo"]["id"]
    client.patch(f"/api/todos/{t}", json={"done": True}, headers=auth)
    m = client.get(f"/api/meetings/{m['id']}", headers=auth).json()
    assert m["before"]["todos"][0]["todo"]["done_at"]
    client.patch(f"/api/todos/{t}", json={"done": False}, headers=auth)

    # 되돌리기: AI가 뽑은 결정은 남고, 넘긴 항목은 사라진다
    m = client.delete(f"/api/meeting-items/{ai['id']}/carry", headers=auth).json()
    assert ai["id"] in [i["id"] for i in m["items"]]
    p = next(i for i in m["items"] if i["from_item_id"] == price["id"])
    m = client.delete(f"/api/meeting-items/{p['id']}/carry", headers=auth).json()
    assert p["id"] not in [i["id"] for i in m["items"]]
    assert {x["item"]["text"]: x["item"]["status"] for x in m["before"]["opens"]} == {"홍보 방법": "ok", "가격": "todo"}

    # 셋째 회의는 첫 회의에 남은 것까지 본다
    third = make(client, auth, prev_id=second["id"], use_ai=False).json()
    assert {"홍보 방법", "가격", "로고"} <= {x["item"]["text"] for x in third["before"]["opens"]}
    # 가운데 회의를 지우면 답이 무르고, 셋째는 첫 회의에 이어진다
    assert client.delete(f"/api/meetings/{second['id']}", headers=auth).status_code == 204
    third = client.get(f"/api/meetings/{third['id']}", headers=auth).json()
    assert third["before"]["title"] == "첫 회의" and len(third["before"]["opens"]) == 4
    client.delete(url, headers=auth)
    assert client.get(f"/api/meetings/{third['id']}", headers=auth).json()["before"] is None


def test_cannot_follow_someone_elses_meeting(client, auth):
    m = make(client, auth, use_ai=False).json()
    other = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "남", "consent_ai_transfer": True}).json()
    h = {"Authorization": f"Bearer {other['token']}"}
    assert client.get(f"/api/meetings/{m['id']}/leftovers", headers=h).status_code == 404
    assert make(client, h, prev_id=m["id"], use_ai=False).status_code == 404


def test_speakers_from_transcript():
    talk = "장소: 학교\n민지: 하나\n준호: 둘\n민지: 셋\n준호: 넷\n참석자 1: 다섯\n참석자 1: 여섯\n10:30 시작"
    assert service.speakers(talk) == ["민지", "준호"]


def test_deleted_found_todo_stays_away(client, auth):
    m = make(client, auth).json()
    client.delete(f"/api/todos/{m['todos'][0]['id']}", headers=auth)
    m = client.get(f"/api/meetings/{m['id']}", headers=auth).json()
    assert m["todos"] == [] and of(m, "todo")[0]["status"] == "dropped"


def test_options_for_undecided(client, auth, logs):
    m = make(client, auth).json()
    item = of(m, "open")[0]
    url = f"/api/meeting-items/{item['id']}/options"
    first = client.post(url, headers=auth).json()
    assert len(first) == 3 and {o["kind"] for o in first} == {"decide", "do"}
    assert client.post(url, headers=auth).json() == first  # 다시 열어도 새로 부르지 않는다
    assert sum(q.question_type == "meeting_options" for q in logs()) == 1
    q = logs()[-1]
    assert "meeting→" in q.route_reason and q.raw_output is None and "홍보" not in q.context_summary
    more = client.post(f"{url}?more=true", headers=auth).json()
    assert not {o["text"] for o in more} & {o["text"] for o in first}

    # 고르면 정한 것이 되고, 잘못 골랐으면 원래 글로 돌아간다
    m = client.patch(f"/api/meeting-items/{item['id']}", json={"kind": "decided", "text": more[0]["text"]}, headers=auth).json()
    got = next(i for i in m["items"] if i["id"] == item["id"])
    assert (got["kind"], got["text"], got["asked"]) == ("decided", more[0]["text"], item["text"])
    assert client.post(url, headers=auth).status_code == 400
    m = client.patch(f"/api/meeting-items/{item['id']}", json={"kind": "open"}, headers=auth).json()
    got = next(i for i in m["items"] if i["id"] == item["id"])
    assert (got["kind"], got["text"], got["asked"]) == ("open", item["text"], None)

    llm = client.app.state.app_state.llm
    llm.spent_total = lambda _p: 5.0
    assert client.post(f"{url}?more=true", headers=auth).status_code == 503
    assert client.post(url, headers=auth).status_code == 200  # 받아 둔 추천은 그대로 보인다


def test_options_filter():
    data = {"options": [{"kind": "decide", "text": "단톡방부터!", "why": ""}, {"kind": "x", "text": "ㄱ"}, {"kind": "do", "text": "물어본다", "why": None}, {"kind": "do", "text": "물어 본다", "why": ""}]}
    assert [o["text"] for o in service.options(data, ["단톡방 부터"])] == ["물어본다"]


def test_answers_before_reading(client, auth):
    r = post(client, auth).json()  # 정리를 기다리지 않고 바로 돌아온다
    assert (r["state"], r["items"], r["mindmap_id"]) == ("reading", [], None)
    m = client.get(f"/api/meetings/{r['id']}", headers=auth).json()
    assert m["state"] == "ready" and m["items"] and m["mindmap_id"] and m["title"] == "(가짜) 회의"
    assert make(client, auth, title="내 제목").json()["title"] == "내 제목"


def test_reading_is_failed_after_restart(client, auth):
    m = make(client, auth).json()
    db = next(get_db())
    db.get(Meeting, m["id"]).state = "reading"
    db.commit()
    db.close()
    assert client.get(f"/api/meetings/{m['id']}", headers=auth).json()["state"] == "failed"
    assert client.get("/api/meetings", headers=auth).json()[0]["state"] == "failed"


async def test_meeting_calls_think_less_and_wait_longer(settings):
    seen = []

    class Look(Provider):
        name = "openai"

        async def complete(self, model, prompt, json_schema):
            seen.append((prompt.effort, prompt.timeout))
            return ProviderResult('{"a": 1}')

    llm = LLMClient({"openai": Look()}, ModelsConfig.load(settings.config_dir / "models.yaml"), 20.0, lambda _p: 0.0)
    await llm.generate(PROMPT, "meeting")
    await llm.generate(PROMPT, "cheap")
    assert seen == [("low", 90), (None, None)]
    assert PROMPT.effort is None


def test_open_items_know_where_to_go(client, auth):
    talk = "민지: 알림은 아침 아니면 밤?\n준호: 가격은 얼마로 하지?\n민지: 뭔가 답답한데 왜 그럴까?\n준호: 홍보는 어떻게 하지?\n민지: 학교 허락은 누가 받지?"
    m = make(client, auth, text=talk).json()
    ways = {i["text"].split(": ")[1].split()[0]: i["route"] for i in of(m, "open")}
    assert {k: v["way"] for k, v in ways.items()} == {"알림은": "choose", "가격은": "info", "뭔가": "problem", "홍보는": "ideas", "학교": "talk"}
    assert len(ways["알림은"]["choices"]) == 2 and ways["가격은"]["next"]
    # 아니라고 하면 두 번째 상황으로, 다시 누르면 제자리로. 할 일로 보냈던 것이면 꺼낸다
    price = next(i for i in of(m, "open") if i["route"]["way"] == "info")
    client.post(f"/api/meetings/{m['id']}/todos", json={"text": "알아보기", "item_id": price["id"]}, headers=auth)
    m = client.patch(f"/api/meeting-items/{price['id']}", json={"way": price["route"]["second"]}, headers=auth).json()
    got = next(i for i in m["items"] if i["id"] == price["id"])
    assert m["todos"] == [] and got["status"] == "ok" and (got["route"]["way"], got["route"]["second"]) == ("think", "ideas")
    m = client.patch(f"/api/meeting-items/{price['id']}", json={"way": "info"}, headers=auth).json()
    assert next(i for i in m["items"] if i["id"] == price["id"])["route"]["next"] == price["route"]["next"]
    item = next(i for i in of(m, "open") if i["route"]["way"] == "ideas")
    url = f"/api/meeting-items/{item['id']}"
    now = client.patch(url, json={"way": "choose"}, headers=auth).json()
    got = next(i for i in now["items"] if i["id"] == item["id"])
    assert got["route"]["way"] == "choose" and got["status"] == item["status"]
    assert client.patch(url, json={"way": "없는 곳"}, headers=auth).status_code == 422
    # 직접 적은 안건은 판단한 적이 없다
    m = client.post(f"/api/meetings/{m['id']}/items", json={"kind": "open", "text": "이름은?"}, headers=auth).json()
    assert of(m, "open")[-1]["route"] is None


def test_route_uses_only_what_was_said():
    lines = ["지호: 알림은 아침에 보내자.", "하은: 저는 밤이 좋아요."]
    r = service.route({
        "way": "choose", "second": "choose", "why": "갈렸어요", "next": "x",
        "choices": ["알림은 아침에 보낸다", "알림은 밤에 보낸다", "이메일로 대신한다", 3],
    }, lines)
    assert r == {
        "way": "choose", "second": "think", "why": "갈렸어요", "choices": ["알림은 아침에 보낸다", "알림은 밤에 보낸다"],
        "next": ""}
    assert service.route({"way": "talk", "second": "choose"}, lines)["second"] == "think"  # 고를 답이 없으면 고르기로 보내지 않는다
    assert service.route({"way": "choose", "choices": ["알림은 아침에 보낸다"]}, lines)["way"] == service.UNSURE  # 고를 것이 없다
    assert service.route({}, lines)["way"] == service.route({"way": "몰라"}, lines)["way"] == service.UNSURE


def test_item_with_its_answers_written_never_asks_for_ideas():
    for text, want in (
        ("알림을 낮에 보낼지 저녁에 보낼지", ["알림을 낮에 보내기", "알림을 저녁에 보내기"]),
        ("메모를 자동으로 묶을지, 아니면 직접 묶게 할지 정하지 못함", ["메모를 자동으로 묶기", "직접 묶게 하기"]),
        ("로그인을 넣을지 말지", ["로그인을 넣기", "하지 않기"]),
        ("앱을 직접 만들지 외주로 맡길지", ["앱을 직접 만들기", "외주로 맡기기"]),
        ("알림 시간은 낮이냐 저녁이냐", ["낮", "저녁"]),
        ("낮과 저녁 중 언제 알림을 보낼지", ["낮", "저녁"]),
        ("무엇을 먼저 할지 언제 할지", []), ("앱 이름을 무엇으로 할지", []), ("공지를 어떻게 할지", []),
        ("홍보 방법", []), ("회의와 개발 중 생긴 문제", []),
    ):
        assert service.either(text) == want, text
    text = "알림을 낮에 보낼지 저녁에 보낼지"
    r = service.route({"way": "ideas", "text": text}, [])
    assert r["way"] == "choose" and len(r["choices"]) == 2
    assert service.route({"way": "talk", "text": text}, [])["way"] == "talk"
    assert service.seen(text, None)["way"] == service.seen(text, {"way": "ideas", "next": "x"})["way"] == "choose"
    assert service.seen("홍보 방법", None) is None
    # 사용자가 아니라고 해서 바꾼 것은 다시 고르기로 돌리지 않고, 또 누르면 돌아온다
    turned = service.turn(text, r, "ideas")
    assert service.seen(text, turned)["way"] == "ideas" and service.turn(text, turned, "choose")["choices"] == r["choices"]


def test_old_and_handwritten_items_get_judged_once(client, auth, logs):
    m = make(client, auth, text="민지: 홍보는 어떻게 하지?").json()
    assert m["unread"] == []
    for text in ("알림은 아침 아니면 밤?", "이름은?"):
        m = client.post(f"/api/meetings/{m['id']}/items", json={"kind": "open", "text": text}, headers=auth).json()
    db = next(get_db())
    old = db.get(MeetingItem, of(m, "open")[0]["id"])
    old.route = {"way": "ideas", "why": "", "next": "", "choices": []}  # 맞춘 질문이 없던 때 정리한 안건
    db.commit()
    db.close()
    m = client.get(f"/api/meetings/{m['id']}", headers=auth).json()
    assert m["unread"] == [i["id"] for i in of(m, "open")]
    m = client.post(f"/api/meetings/{m['id']}/routes", headers=auth).json()
    assert m["unread"] == [] and [i["route"]["way"] for i in of(m, "open")] == ["ideas", "choose", "ideas"]
    client.post(f"/api/meetings/{m['id']}/routes", headers=auth)
    q = [q for q in logs() if q.question_type == "meeting_route"]
    assert len(q) == 1 and q[0].raw_output is None and "meeting→" in q[0].route_reason
    # 글을 고치면 다시 판단하고, 사용자가 상황을 바꾸면 그대로 둔다
    first, second = of(m, "open")[:2]
    assert client.patch(f"/api/meeting-items/{first['id']}", json={"text": "전단을 뿌릴지 말지"}, headers=auth).json()["unread"] == [first["id"]]
    assert client.patch(f"/api/meeting-items/{second['id']}", json={"way": "ideas"}, headers=auth).json()["unread"] == [first["id"]]


def test_without_ai_nothing_is_sent_but_plain_choices_show(client, auth, logs):
    m = make(client, auth, use_ai=False).json()
    m = client.post(f"/api/meetings/{m['id']}/items", json={"kind": "open", "text": "전단을 뿌릴지 말지"}, headers=auth).json()
    assert m["unread"] == [] and of(m, "open")[0]["route"]["way"] == "choose"
    client.post(f"/api/meetings/{m['id']}/routes", headers=auth)
    assert logs() == []


def note(n, text, **more):
    return {"id": n, "text": text, **more}


def test_other_way_goes_through_every_way():
    r, seen = {"way": "info", "second": "think"}, ["info"]
    for _ in range(4):
        r = service.turn("가격은 얼마로 하지?", r, r["second"])
        seen.append(r["way"])
    assert seen == ["info", "think", "ideas", "talk", "problem"] and r["second"] == "info"  # 고를 답이 없어 고르기는 건너뛴다
    assert service.turn("가격은 얼마로 하지?", r, "talk")["way"] == "talk"  # 되돌리기


def test_cards_fit_the_item_and_leave_one_line(client, auth, logs):
    m = make(client, auth, text="민지: 알림은 아침 아니면 밤?\n준호: 발표 순서가 뒤죽박죽이네?\n민지: 가격은 얼마로 하지?\n준호: 학교 허락은 누가 받지?").json()
    items = {i["route"]["way"]: i for i in of(m, "open")}
    url = lambda way, rest="": f"/api/meeting-items/{items[way]['id']}/board/{way}{rest}"  # noqa: E731
    before = len(logs())
    got = client.get(url("choose"), headers=auth).json()
    assert got["choices"] == items["choose"]["route"]["choices"] and got["cards"] == [] and got["auto"]
    assert client.post(url("choose", "/line"), headers=auth).json() == {"line": ""} and len(logs()) == before  # 적은 것이 없으면 AI를 부르지 않는다
    for way in ("choose", "think", "info", "talk"):
        got = client.post(url(way, "/cards"), headers=auth).json()
        assert {c["name"] for c in got["cards"]} == {c["name"] for c in decks.DECKS[way]["cards"]} and got["deck"] == len(got["cards"])
        assert all(c["ask"].endswith("?") and c["example"] and not c["fixed"] for c in got["cards"])
    calls = len(logs())
    assert len(client.post(url("think", "/cards"), headers=auth).json()["cards"]) == 4 and len(logs()) == calls  # 다 만든 묶음은 더 부르지 않는다
    notes = [note(1, "받는 사람이 여유롭다", card="가장 중요한 것"), note(2, "밤", source="ai")]
    assert client.put(url("choose"), json={"notes": notes}, headers=auth).status_code == 204
    other = client.get(url("choose").replace("/choose", "/think"), headers=auth).json()
    assert [n["text"] for n in other["notes"]] == ["받는 사람이 여유롭다", "밤"] and other["cards"] == []  # 방법을 바꿔도 적은 것은 그대로
    assert client.post(url("choose", "/line"), headers=auth).json()["line"]
    assert all(q.raw_output is None and "meeting→" in q.route_reason for q in logs()[before:])

    end = lambda way, line: client.post(url(way, "/done"), json={"line": line}, headers=auth).json()  # noqa: E731
    pick = lambda m, way: next(i for i in m["items"] if i["id"] == items[way]["id"])  # noqa: E731
    got = pick(end("choose", "알림은 밤에 보낸다 (여유로워서)"), "choose")
    assert (got["kind"], got["text"], got["asked"]) == ("decided", "알림은 밤에 보낸다 (여유로워서)", items["choose"]["text"])
    got = pick(client.patch(f"/api/meeting-items/{got['id']}", json={"kind": "open"}, headers=auth).json(), "choose")
    assert got["text"] == items["choose"]["text"] and len(client.get(url("choose"), headers=auth).json()["notes"]) == 2  # 되돌려도 적은 것은 남는다
    assert pick(end("think", "발표는 준호부터"), "think")["kind"] == "decided"
    for way in ("info", "talk"):
        got = pick(end(way, f"{way} 한 줄"), way)
        assert (got["kind"], got["status"], got["line"]) == ("open", "skipped", f"{way} 한 줄")
    assert client.get(url("info").replace("/board/info", "/board/problem"), headers=auth).status_code == 422  # 문제가 흐린 안건은 첫 번째 다이아로

    after = make(client, auth, prev_id=m["id"]).json()  # 다음 회의로 이어진다
    left = {x["item"]["text"]: x["item"]["line"] for x in after["before"]["opens"]}
    assert left[items["info"]["text"]] == "info 한 줄"
    after = client.post(f"/api/meetings/{after['id']}/carry", json={"item_id": items["talk"]["id"], "to": "open"}, headers=auth).json()
    assert next(i for i in after["items"] if i["from_item_id"] == items["talk"]["id"])["line"] == "talk 한 줄"


def test_idea_cards_without_ai(client, auth, logs):
    m = make(client, auth, use_ai=False).json()
    item = client.post(f"/api/meetings/{m['id']}/items", json={"kind": "open", "text": "홍보를 어떻게 하지"}, headers=auth).json()["items"][-1]
    url, before = f"/api/meeting-items/{item['id']}/board/ideas/cards", len(logs())
    cards = client.post(url, headers=auth).json()["cards"]
    assert len(cards) == 3 and all(c["fixed"] and c["ask"] for c in cards) and len(logs()) == before  # AI에 보내지 않고 정해 둔 질문으로
    cards = client.post(url + "?asked=true", headers=auth).json()["cards"]
    assert len(cards) == 3 and not any(c["fixed"] for c in cards)  # 맞춰 달라고 누르면 그 자리를 바꾼다


def test_unclear_problem_goes_through_first_diamond_and_back(client, auth, logs, monkeypatch):
    m = make(client, auth, text="민지: 뭔가 답답한데 왜 그럴까?").json()
    db = next(get_db())
    item = of(m, "open")[0]
    db.get(MeetingItem, item["id"]).quote = "민지: 뭔가 답답한데 왜 그럴까?\n준호: 회의가 늘 늦게 끝나서 다들 지쳐요."
    db.commit()
    go = lambda: client.post(f"/api/meeting-items/{item['id']}/start", json={"to": "discover"}, headers=auth).json()["idea"]  # noqa: E731
    idea = go()
    assert idea["quick"] is False and idea["from_item"] == item["id"]
    cards = [c["text"] for c in client.get(f"/api/ideas/{idea['id']}/cards", headers=auth).json()]
    assert "회의가 늘 늦게 끝나서 다들 지쳐요." in cards  # 회의에서 나온 말을 다시 적지 않는다
    sent = []
    real = client.app.state.app_state.llm.generate

    async def spy(prompt, *a, **k):
        sent.append(prompt.user)
        return await real(prompt, *a, **k)

    monkeypatch.setattr(client.app.state.app_state.llm, "generate", spy)
    first = client.post(f"/api/ideas/{idea['id']}/discover", json={}, headers=auth).json()
    assert first["model_provider"] != "fixed" and "meeting→" in logs()[-1].route_reason
    assert all(s in sent[-1] for s in (m["title"], "준호: 회의가 늘 늦게 끝나서 다들 지쳐요.", item["text"]))  # 짧은 안건 글만으로 묻지 않는다
    back = f"/api/meeting-items/{item['id']}/problem"
    assert client.post(back, headers=auth).status_code == 400  # 아직 풀 문제가 없다
    c = Cluster(idea_id=idea["id"], user_id=1, name="가", statement="나")
    db.add(c)
    db.flush()
    db.add(ProblemDefinition(cluster_id=c.id, user_id=1, who="팀", need="나", insight="다", hmw_text="어떻게 하면 일찍 끝낼까?"))
    db.commit()
    db.close()
    got = of(client.post(back, headers=auth).json(), "open")[0]
    assert (got["route"]["way"], got["status"], got["idea_id"]) == ("ideas", "ok", None)
    assert client.get(f"/api/meeting-items/{item['id']}/board/ideas", headers=auth).json()["centre"] == "어떻게 하면 일찍 끝낼까?"
    client.patch(f"/api/meeting-items/{item['id']}", json={"way": "problem"}, headers=auth)
    assert go()["id"] == idea["id"]  # 다시 찾으러 가면 하던 주제가 이어진다
    got = of(client.patch(f"/api/meeting-items/{item['id']}", json={"way": "ideas"}, headers=auth).json(), "open")[0]
    assert (got["status"], got["idea_id"], got["route"]["next"]) == ("ok", None, "어떻게 하면 일찍 끝낼까?")


def test_way_checker_reads_script_and_grades():
    from scripts.check_ways import grade, script

    assert script("[못 정한 것]\n- 알림 (08:52)\n[대본]\n00:01 지호: 시작할게요.\n") == ["지호: 시작할게요."]
    found = [service.Found("open", "알림 시간", "", route={"way": "talk"}), service.Found("open", "앱 이름", "", route={"way": "ideas"})]
    answers = [{"name": n, "words": [w], "ways": ["ideas"]} for n, w in (("가", "알림"), ("나", "이름"), ("다", "요금"))]
    assert [r[2] for r in grade(found, answers)] == ["틀림", "맞음", "못 찾음"]
