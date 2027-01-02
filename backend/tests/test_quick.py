"""짧은 길: 단계마다 추천에서 골라 결론까지."""
from app.core.db import get_db
from app.models import Idea, QuestionLog
from tests.test_meetings import make

STEPS = ("pain", "problem", "solution", "next")


def planted(client, auth, text="동아리 홍보가 어렵다"):
    idea = client.post("/api/ideas", json={"raw_text": text}, headers=auth).json()
    return client.post(f"/api/ideas/{idea['id']}/grow", headers=auth).json()


def read(client, auth, i):
    return client.get(f"/api/ideas/{i}/quick", headers=auth).json()


def suggest(client, auth, i, step, more=False):
    return client.post(f"/api/ideas/{i}/quick/{step}/options?more={str(more).lower()}", headers=auth)


def put(client, auth, i, step, text):
    return client.put(f"/api/ideas/{i}/quick/{step}", json={"text": text}, headers=auth)


def at(path, step):
    return next(s for s in path["steps"] if s["key"] == step)


def walk(client, auth, i, steps=STEPS):
    for step in steps:
        options = at(suggest(client, auth, i, step).json(), step)["options"]
        assert len(options) == 3
        path = put(client, auth, i, step, options[0]["text"]).json()
    return path


def test_pick_to_the_end_leaves_cards_problem_solution_and_first_step(client, auth):
    idea = planted(client, auth)
    assert idea["quick"] is True
    i = idea["id"]
    assert read(client, auth, i)["now"] == "pain"
    path = walk(client, auth, i)
    assert path["now"] is None and path["mission_id"] and path["meeting_id"] is None
    assert at(path, "pain")["pick"]["text"] in [c["text"] for c in client.get(f"/api/ideas/{i}/cards", headers=auth).json()]
    d = client.get(f"/api/definitions?idea_id={i}", headers=auth).json()[0]
    assert d["hmw_text"] == at(path, "problem")["pick"]["text"] and d["source"] == "quick"
    assert [s["text"] for s in client.get(f"/api/definitions/{d['id']}/solutions", headers=auth).json()] == [at(path, "solution")["pick"]["text"]]
    missions = client.get("/api/missions/open", headers=auth).json()
    assert [m["mission"]["text"] for m in missions] == [at(path, "next")["pick"]["text"]]
    done = client.patch(f"/api/missions/{path['mission_id']}", json={"status": "done", "result": "두 명이 좋다고 했다"}, headers=auth)
    assert done.status_code == 200 and read(client, auth, i)["mission_id"] is None


def test_changing_an_earlier_pick_keeps_later_ones_for_review(client, auth):
    i = planted(client, auth)["id"]
    was = walk(client, auth, i)
    path = put(client, auth, i, "problem", "어떻게 하면 혼자 온 사람도 편하게 들를까?").json()
    assert path["now"] == "solution"
    left = at(path, "solution")
    assert left["pick"]["stale"] and left["pick"]["text"] == at(was, "solution")["pick"]["text"] and left["options"] == []
    put(client, auth, i, "solution", left["pick"]["text"])  # 그대로 두기
    path = put(client, auth, i, "next", at(was, "next")["pick"]["text"]).json()
    assert path["now"] is None
    defs = client.get(f"/api/definitions?idea_id={i}", headers=auth).json()
    assert [d["hmw_text"] for d in defs] == ["어떻게 하면 혼자 온 사람도 편하게 들를까?"]  # 새로 쌓이지 않고 고쳐진다
    assert len(client.get(f"/api/definitions/{defs[0]['id']}/solutions", headers=auth).json()) == 1
    assert len(client.get("/api/missions/open", headers=auth).json()) == 1


def test_clear_problem_skips_the_first_step(client, auth):
    i = planted(client, auth)["id"]
    path = put(client, auth, i, "problem", "어떻게 하면 홍보 글을 덜 쓸까?").json()
    assert [s["key"] for s in path["steps"]] == ["problem", "solution", "next"] and path["now"] == "solution"
    assert put(client, auth, i, "next", "먼저").status_code == 400  # 해결책을 건너뛸 수는 없다
    path = put(client, auth, i, "pain", "글쓰기가 힘들다").json()  # 문제부터 다시
    assert path["now"] == "problem" and at(path, "problem")["pick"]["stale"]


def test_more_gives_new_options_and_asks_once_otherwise(client, auth):
    i = planted(client, auth)["id"]
    first = at(suggest(client, auth, i, "pain").json(), "pain")["options"]
    assert at(suggest(client, auth, i, "pain").json(), "pain")["options"] == first
    assert at(suggest(client, auth, i, "pain", more=True).json(), "pain")["options"] != first


def test_late_suggestions_do_not_overwrite_a_new_choice(client, auth, monkeypatch):
    from app.api import quick

    i = planted(client, auth)["id"]
    put(client, auth, i, "pain", "처음 고른 것")
    real = quick.generate_structured

    async def slow(db, *a, **k):
        got = await real(db, *a, **k)
        other = next(get_db())
        row = other.get(Idea, i)
        row.quick = quick.service.put(row.quick, "pain", "바꾼 것")
        other.commit()
        other.close()
        return got

    monkeypatch.setattr(quick, "generate_structured", slow)
    path = suggest(client, auth, i, "problem").json()
    assert at(path, "pain")["pick"]["text"] == "바꾼 것" and at(path, "problem")["options"] == []


def test_failed_ai_says_so_and_direct_writing_still_works(client, auth, monkeypatch):
    from app.api import quick

    async def none(*a, **k):
        return None, None

    monkeypatch.setattr(quick, "generate_structured", none)
    i = planted(client, auth)["id"]
    assert suggest(client, auth, i, "pain").status_code == 503
    assert put(client, auth, i, "pain", "  ").status_code == 400
    assert put(client, auth, i, "pain", "직접 쓴 것").json()["now"] == "problem"


def test_moving_to_the_long_way_keeps_what_was_picked(client, auth):
    i = planted(client, auth)["id"]
    walk(client, auth, i, ("pain", "problem"))
    for _ in range(2):  # 두 번 불러도 하나
        client.post(f"/api/ideas/{i}/quick/keep", headers=auth)
    assert len(client.get(f"/api/ideas/{i}/cards", headers=auth).json()) == 2
    assert len(client.get(f"/api/definitions?idea_id={i}", headers=auth).json()) == 1


def test_old_topic_starts_from_its_problem(client, auth):
    i = planted(client, auth)["id"]
    c = client.post(f"/api/ideas/{i}/clusters", json={"name": "묶음"}, headers=auth).json()
    client.post(f"/api/clusters/{c['id']}/definition", json={"who": "나", "need": "쉼", "insight": "바빠서", "hmw_text": "어떻게 하면 쉴까?"}, headers=auth)
    db = next(get_db())
    db.get(Idea, i).quick = None  # 짧은 길이 생기기 전에 키우던 주제
    db.commit()
    assert client.get(f"/api/ideas/{i}", headers=auth).json()["quick"] is False
    path = walk(client, auth, i, ("solution", "next"))
    assert at(path, "problem")["pick"]["text"] == "어떻게 하면 쉴까?" and path["now"] is None
    assert len(client.get(f"/api/definitions?idea_id={i}", headers=auth).json()) == 1
    db.close()


def open_item(client, auth, **extra):
    m = make(client, auth, text="민지: 좋아, 그렇게 하자.\n준호: 홍보는 어떻게 하지?\n민지: 글쎄.", **extra).json()
    return m, next(x for x in m["items"] if x["kind"] == "open")


def test_meeting_item_ends_as_decision_and_todo(client, auth):
    m, item = open_item(client, auth)
    r = client.post(f"/api/meeting-items/{item['id']}/start", json={"to": "develop", "hmw_text": "어떻게 알릴까?"}, headers=auth).json()
    i = r["idea"]["id"]
    path = read(client, auth, i)
    assert path["now"] == "solution" and path["meeting_id"] == m["id"] and path["auto"]
    path = walk(client, auth, i, ("solution", "next"))
    now = client.get(f"/api/meetings/{m['id']}", headers=auth).json()
    done = next(x for x in now["items"] if x["id"] == item["id"])
    assert done["kind"] == "decided" and done["text"] == at(path, "solution")["pick"]["text"] and done["asked"] == item["text"]
    assert at(path, "next")["pick"]["text"] in [t["text"] for t in now["todos"]]
    put(client, auth, i, "next", "포스터 시안 하나 만들기")  # 다시 골라도 할 일은 하나
    todos = [t["text"] for t in client.get(f"/api/meetings/{m['id']}", headers=auth).json()["todos"] if t["item_id"] == item["id"]]
    assert todos == ["포스터 시안 하나 만들기"]
    assert client.get("/api/missions/open", headers=auth).json() == []
    db = next(get_db())
    logs = db.query(QuestionLog).filter(QuestionLog.question_type.like("quick_%")).all()
    assert logs and all(q.raw_output is None for q in logs)  # 회의에서 나온 말은 기록에 남기지 않는다
    db.close()


def test_vague_meeting_item_starts_from_the_first_step(client, auth):
    _, item = open_item(client, auth)
    r = client.post(f"/api/meeting-items/{item['id']}/start", json={"to": "discover"}, headers=auth).json()
    assert read(client, auth, r["idea"]["id"])["now"] == "pain"


def test_others_cannot_see_it(client, auth):
    i = planted(client, auth)["id"]
    other = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "다른사람", "consent_ai_transfer": True}).json()
    assert client.get(f"/api/ideas/{i}/quick", headers={"Authorization": f"Bearer {other['token']}"}).status_code == 404
