"""짧은 길: 마인드맵에 모으고 하나로 좁히며 결론까지."""
from app.core.db import get_db
from app.models import Idea, QuestionLog
from app.services import decks
from app.services.meeting import said
from tests.test_meetings import make

STEPS = ("pain", "problem", "ideas", "solution", "next")
GATHER = ("pain", "ideas")


def planted(client, auth, text="동아리 홍보가 어렵다"):
    idea = client.post("/api/ideas", json={"raw_text": text}, headers=auth).json()
    return client.post(f"/api/ideas/{idea['id']}/grow", headers=auth).json()


def read(client, auth, i):
    return client.get(f"/api/ideas/{i}/quick", headers=auth).json()


def suggest(client, auth, i, step, more=False):
    return client.post(f"/api/ideas/{i}/quick/{step}/options?more={str(more).lower()}", headers=auth)


def add(client, auth, i, step, text):
    return client.post(f"/api/ideas/{i}/quick/{step}/branches", json={"text": text}, headers=auth)


def texts(path, step):
    return [b["text"] for b in path["branches"][step] if b["on"] and not b["head"]]


def put(client, auth, i, step, text=""):
    return client.put(f"/api/ideas/{i}/quick/{step}", json={"text": text}, headers=auth)


def at(path, step):
    return next(s for s in path["steps"] if s["key"] == step)


def walk(client, auth, i, steps=STEPS):
    for step in steps:
        if step == "solution":  # 추천을 새로 받지 않고 모은 것에서 고른다
            path = put(client, auth, i, step, texts(read(client, auth, i), "ideas")[0]).json()
            continue
        if step == "ideas":
            cards = client.post(f"/api/ideas/{i}/quick/ideas/cards", headers=auth).json()["cards"]
            options = [{"text": c["example"]} for c in cards]
        elif step == "next":  # 결론 뒤에 하고 싶을 때만
            options = [{"text": t} for t in client.post(f"/api/ideas/{i}/quick/trial", headers=auth).json()["tries"]]
        else:
            options = at(suggest(client, auth, i, step).json(), step)["options"]
        assert len(options) == 3
        if step in GATHER:
            for o in options[:2]:
                add(client, auth, i, step, o["text"])
        path = put(client, auth, i, step, "" if step in GATHER else options[0]["text"]).json()
    return path


def test_pick_to_the_end_leaves_cards_problem_solution_and_first_step(client, auth):
    idea = planted(client, auth)
    assert idea["quick"] is True
    i = idea["id"]
    assert read(client, auth, i)["now"] == "pain"
    path = walk(client, auth, i)
    assert path["now"] is None and path["mission_id"] and path["meeting_id"] is None
    assert set(texts(path, "pain")) <= {c["text"] for c in client.get(f"/api/ideas/{i}/cards", headers=auth).json()}
    d = client.get(f"/api/definitions?idea_id={i}", headers=auth).json()[0]
    assert d["hmw_text"] == at(path, "problem")["pick"]["text"] and d["source"] == "quick"
    assert [s["text"] for s in client.get(f"/api/definitions/{d['id']}/solutions", headers=auth).json()] == texts(path, "ideas")
    missions = client.get("/api/missions/open", headers=auth).json()
    assert [m["mission"]["text"] for m in missions] == [at(path, "next")["pick"]["text"]]
    done = client.patch(f"/api/missions/{path['mission_id']}", json={"status": "done", "result": "두 명이 좋다고 했다"}, headers=auth)
    assert done.status_code == 200 and read(client, auth, i)["mission_id"] is None


def test_changing_an_earlier_pick_keeps_later_ones_for_review(client, auth):
    i = planted(client, auth)["id"]
    was = walk(client, auth, i)
    path = put(client, auth, i, "problem", "어떻게 하면 혼자 온 사람도 편하게 들를까?").json()
    assert path["now"] == "ideas" and at(path, "ideas")["options"] == []
    assert texts(path, "ideas") == texts(was, "ideas")
    assert put(client, auth, i, "ideas").json()["now"] == "solution"  # 모은 것 그대로
    path = put(client, auth, i, "solution", at(was, "solution")["pick"]["text"]).json()
    assert path["now"] is None and at(path, "next")["pick"] is None and path["mission_id"] is None  # 전에 시험하려던 일은 따라오지 않는다
    path = put(client, auth, i, "next", at(was, "next")["pick"]["text"]).json()
    assert path["now"] is None
    defs = client.get(f"/api/definitions?idea_id={i}", headers=auth).json()
    assert [d["hmw_text"] for d in defs] == ["어떻게 하면 혼자 온 사람도 편하게 들를까?"]  # 새로 쌓이지 않고 고쳐진다
    assert len(client.get(f"/api/definitions/{defs[0]['id']}/solutions", headers=auth).json()) == 2
    assert len(client.get("/api/missions/open", headers=auth).json()) == 1


def test_clear_problem_skips_the_first_step(client, auth):
    i = planted(client, auth)["id"]
    path = put(client, auth, i, "problem", "어떻게 하면 홍보 글을 덜 쓸까?").json()
    assert [s["key"] for s in path["steps"] if s["used"]] == ["problem", "ideas", "solution"] and path["now"] == "ideas"
    assert put(client, auth, i, "next", "먼저").status_code == 400  # 해결책을 건너뛸 수는 없다
    assert at(suggest(client, auth, i, "pain").json(), "pain")["options"]  # 건너뛴 단계도 다시 열면 추천이 나온다
    add(client, auth, i, "pain", "글쓰기가 힘들다")
    path = put(client, auth, i, "pain").json()  # 문제부터 다시
    assert path["now"] == "problem" and at(path, "problem")["pick"]["stale"]


def test_more_gives_new_options_and_asks_once_otherwise(client, auth):
    i = planted(client, auth)["id"]
    first = at(suggest(client, auth, i, "pain").json(), "pain")["options"]
    assert at(suggest(client, auth, i, "pain").json(), "pain")["options"] == first
    assert at(suggest(client, auth, i, "pain", more=True).json(), "pain")["options"] != first


def test_late_suggestions_do_not_overwrite_a_new_choice(client, auth, monkeypatch):
    from app.api import quick

    i = planted(client, auth)["id"]
    add(client, auth, i, "pain", "처음 모은 것")
    put(client, auth, i, "pain")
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
    assert put(client, auth, i, "pain").status_code == 400  # 하나도 안 모았다
    assert add(client, auth, i, "pain", "  ").status_code == 400
    add(client, auth, i, "pain", "직접 쓴 것")
    assert put(client, auth, i, "pain").json()["now"] == "problem"


def test_moving_to_the_long_way_keeps_what_was_picked(client, auth):
    i = planted(client, auth)["id"]
    walk(client, auth, i, ("pain", "problem"))
    for _ in range(2):  # 두 번 불러도 하나
        client.post(f"/api/ideas/{i}/quick/keep", headers=auth)
    assert len(client.get(f"/api/ideas/{i}/cards", headers=auth).json()) == 3
    assert len(client.get(f"/api/definitions?idea_id={i}", headers=auth).json()) == 1


def test_old_topic_starts_from_its_problem(client, auth):
    i = planted(client, auth)["id"]
    c = client.post(f"/api/ideas/{i}/clusters", json={"name": "묶음"}, headers=auth).json()
    client.post(f"/api/clusters/{c['id']}/definition", json={"who": "나", "need": "쉼", "insight": "바빠서", "hmw_text": "어떻게 하면 쉴까?"}, headers=auth)
    db = next(get_db())
    db.get(Idea, i).quick = None  # 짧은 길이 생기기 전에 키우던 주제
    db.commit()
    assert client.get(f"/api/ideas/{i}", headers=auth).json()["quick"] is False
    path = walk(client, auth, i, ("ideas", "solution", "next"))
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
    assert path["now"] == "ideas" and path["meeting_id"] == m["id"] and path["auto"]
    path = walk(client, auth, i, ("ideas", "solution", "next"))
    now = client.get(f"/api/meetings/{m['id']}", headers=auth).json()
    done = next(x for x in now["items"] if x["id"] == item["id"])
    assert done["kind"] == "decided" and done["text"] == at(path, "solution")["pick"]["text"] and done["asked"] == item["text"]
    assert at(path, "next")["pick"]["text"] in [t["text"] for t in now["todos"]]
    put(client, auth, i, "next", "포스터 시안 하나 만들기")  # 다시 골라도 할 일은 하나
    todos = [t["text"] for t in client.get(f"/api/meetings/{m['id']}", headers=auth).json()["todos"] if t["item_id"] == item["id"]]
    assert todos == ["포스터 시안 하나 만들기"]
    assert client.get("/api/missions/open", headers=auth).json() == []
    db = next(get_db())
    logs = db.query(QuestionLog).filter(QuestionLog.question_type.in_(("cards", "trial"))).all()
    assert logs and all(q.raw_output is None for q in logs)  # 회의에서 나온 말은 기록에 남기지 않는다
    db.close()


def test_choosing_an_idea_is_enough(client, auth):
    i = planted(client, auth, "용돈 관리가 안 된다")["id"]
    assert client.post(f"/api/ideas/{i}/quick/trial", headers=auth).json() == {"why": "", "tries": []}  # 아직 결론이 없다
    put(client, auth, i, "problem", "어떻게 하면 용돈을 덜 쓸까?")
    add(client, auth, i, "ideas", "저녁에 알림 보내기")
    path = put(client, auth, i, "ideas").json()
    assert path["now"] is None and path["mission_id"] is None
    d = client.get(f"/api/definitions?idea_id={i}", headers=auth).json()[0]
    assert [c["sentence"] for c in client.get(f"/api/definitions/{d['id']}/cards", headers=auth).json()] == ["저녁에 알림 보내기"]
    got = client.post(f"/api/ideas/{i}/quick/trial", headers=auth).json()
    assert got["why"] == "" and len(got["tries"]) == 3  # 쉽게 바꿀 수 있는 것에는 권하지 않는다
    s = client.post(f"/api/definitions/{d['id']}/solutions", json={"text": "월 3천 원 유료 앱"}, headers=auth).json()
    assert client.post(f"/api/solutions/{s['id']}/trial", headers=auth).json()["why"]


def test_topic_stopped_at_the_old_last_step_is_finished(client, auth):
    i = planted(client, auth)["id"]
    put(client, auth, i, "problem", "어떻게 하면 글을 덜 쓸까?")
    add(client, auth, i, "ideas", "사진으로 알리기")
    db = next(get_db())
    from app.services import quick as service
    db.get(Idea, i).quick = service.put(service.put(db.get(Idea, i).quick, "ideas", "사진으로 알리기"), "solution", "사진으로 알리기")
    db.commit()
    assert client.get("/api/one-line-cards", headers=auth).json() == []
    for _ in range(2):
        assert read(client, auth, i)["now"] is None
    assert len(client.get("/api/one-line-cards", headers=auth).json()) == 1
    db.close()


def test_vague_meeting_item_starts_from_the_first_step(client, auth):
    _, item = open_item(client, auth)
    r = client.post(f"/api/meeting-items/{item['id']}/start", json={"to": "discover"}, headers=auth).json()
    assert read(client, auth, r["idea"]["id"])["now"] == "pain"


def test_others_cannot_see_it(client, auth):
    i = planted(client, auth)["id"]
    other = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "다른사람", "consent_ai_transfer": True}).json()
    assert client.get(f"/api/ideas/{i}/quick", headers={"Authorization": f"Bearer {other['token']}"}).status_code == 404


def test_gathering_grows_the_mindmap_and_follows_it(client, auth):
    i = planted(client, auth)["id"]
    first = at(suggest(client, auth, i, "pain").json(), "pain")["options"]
    assert all(o["angle"] for o in first)
    path = add(client, auth, i, "pain", first[0]["text"]).json()
    assert len(at(path, "pain")["options"]) == 2  # 담은 것은 추천에서 빠진다
    add(client, auth, i, "pain", first[0]["text"])  # 두 번 눌러도 하나
    path = add(client, auth, i, "pain", "글이 안 써진다").json()
    assert texts(path, "pain") == [first[0]["text"], "글이 안 써진다"]
    m = client.get(f"/api/mindmaps/{path['map_id']}", headers=auth).json()
    nodes = {n["text"]: n for n in m["nodes"]}
    root = nodes["동아리 홍보가 어렵다"]
    assert nodes[first[0]["text"]]["source"] == "ai" and nodes["글이 안 써진다"]["parent_id"] == root["id"]
    # 마인드맵에서 더한 가지도 따라온다
    r = client.post(f"/api/mindmaps/{m['id']}/nodes", json={"parent_id": nodes["글이 안 써진다"]["id"], "text": "시험 기간엔 더 그렇다"}, headers=auth)
    assert r.status_code == 200
    path = read(client, auth, i)
    assert "시험 기간엔 더 그렇다" in texts(path, "pain")
    # 필요한 것만 고른다. 맵에는 그대로 남는다
    ids = {b["text"]: b["id"] for b in path["branches"]["pain"]}
    path = client.patch(f"/api/ideas/{i}/quick/pain/branches/{ids['글이 안 써진다']}", json={"on": False}, headers=auth).json()
    assert texts(path, "pain") == [first[0]["text"], "시험 기간엔 더 그렇다"] and len(path["branches"]["pain"]) == 3
    assert client.patch(f"/api/ideas/{i}/quick/pain/branches/999999", json={"on": True}, headers=auth).status_code == 404


def write(client, auth, i, step, text):
    return client.post(f"/api/ideas/{i}/quick/{step}/write", json={"text": text}, headers=auth)


def test_free_writing_becomes_a_map_to_choose_from(client, auth):
    i = planted(client, auth)["id"]
    path = write(client, auth, i, "pain", "글쓰기가 힘들다\n아무도 안 읽는다\n- 사진이 없다\n시간이 모자라다").json()
    have = path["branches"]["pain"]
    heads = {b["id"] for b in have if b["head"]}
    assert len(heads) == 2 and texts(path, "pain") == []  # 묶어서 펼쳐 두고, 고르는 것은 사용자
    assert [b["text"] for b in have if b["under"] in heads] == ["글쓰기가 힘들다", "아무도 안 읽는다", "사진이 없다", "시간이 모자라다"]
    assert put(client, auth, i, "pain").status_code == 400
    want = next(b["id"] for b in have if b["text"] == "아무도 안 읽는다")
    client.patch(f"/api/ideas/{i}/quick/pain/branches/{want}", json={"on": True}, headers=auth)
    assert at(put(client, auth, i, "pain").json(), "pain")["pick"]["text"] == "아무도 안 읽는다"
    path = walk(client, auth, i, ("problem", "ideas", "solution", "next"))
    cards = [c["text"] for c in client.get(f"/api/ideas/{i}/cards", headers=auth).json()]
    assert "아무도 안 읽는다" in cards and "사진이 없다" not in cards  # 고른 것만 이어진다


def test_free_writing_works_without_ai_and_twice(client, auth, monkeypatch):
    from app.api import quick

    async def boom(*a, **k):
        raise RuntimeError

    monkeypatch.setattr(quick, "generate_structured", boom)
    i = planted(client, auth)["id"]
    path = write(client, auth, i, "pain", "하나\n둘이다\n셋이다\n넷이다").json()
    assert [b["text"] for b in path["branches"]["pain"]] == ["하나", "둘이다", "셋이다", "넷이다"]
    path = write(client, auth, i, "pain", "둘이다\n다섯이다").json()
    assert len(path["branches"]["pain"]) == 5
    assert write(client, auth, i, "pain", " . ").status_code == 400
    put(client, auth, i, "problem", "어떻게 할까?")
    path = write(client, auth, i, "ideas", "포스터\n영상").json()
    assert texts(path, "ideas") == ["포스터", "영상"]
    drop = path["branches"]["ideas"][0]["id"]
    assert texts(client.delete(f"/api/ideas/{i}/quick/ideas/branches/{drop}", headers=auth).json(), "ideas") == ["영상"]


def test_sorting_keeps_only_what_the_person_wrote():
    from app.services.quick import sort

    data = {"groups": [{"title": "글", "items": ["글쓰기가 힘들다", "내가 안 쓴 말"]}, {"title": "둘", "items": ["사진이 없다", "돈도 없다"]}]}
    got = sort(data, "글쓰기가 힘들다. 근데 사진이 없다\n돈도 없다\n시간이 모자라다")
    assert got == [("", ["글쓰기가 힘들다"]), ("둘", ["사진이 없다", "돈도 없다"]), ("", ["시간이 모자라다"])]


def test_cards_fall_back_to_fixed_questions():
    names = [c["name"] for c in decks.DECKS["ideas"]["cards"]]
    assert decks.hand("ideas", names[:9]) == (decks.DECKS["ideas"]["cards"][9:], 1) and decks.hand("ideas", names)[0] == []
    left, count = decks.hand("info", [])
    got = decks.deal({"cards": [{"name": "이미 아는 것", "ask": "가격을 아는 곳이 있나요?", "example": "가"}, {"name": "확인할 곳", "ask": "묻지 않는 말", "example": "나"}]}, left, count)
    assert [c["fixed"] for c in got] == [False, True, True] and got[2]["example"] == ""
    assert all(c["ask"].endswith("?") for d in decks.DECKS.values() for c in d["cards"])


def test_best_card_comes_first():
    left, count = decks.hand("ideas", [])
    data = {"cards": [{"name": n, "ask": f"{n} 어떨까요?"} for n in ("SCAMPER · 뒤집으면", "없는 카드", "돈이 없다면")]}
    assert [c["name"] for c in decks.deal(data, left, count)] == ["SCAMPER · 뒤집으면", "돈이 없다면", "SCAMPER · 바꾸면"]  # AI가 낸 순서, 모자라면 정해 둔 카드
    left, count = decks.hand("think", [])
    data = {"cards": [{"name": c["name"], "ask": "어떨까요?"} for c in reversed(left)]}
    assert decks.deal(data, left, count, True)[0]["name"] == "지금 아는 것"  # 이어서 묻는 묶음은 순서를 지킨다


def test_idea_cards_pile_up(client, auth):
    i = planted(client, auth)["id"]
    walk(client, auth, i, ("pain", "problem"))
    more = lambda: client.post(f"/api/ideas/{i}/quick/ideas/cards", headers=auth).json()  # noqa: E731
    first = more()["cards"]
    assert len(first) == 3 and all(c["example"] and not c["fixed"] for c in first)
    path = add(client, auth, i, "ideas", first[0]["example"]).json()
    assert path["cards"] == first and path["deck"] == 10
    for n in (6, 9, 10, 10):
        assert len(more()["cards"]) == n
    put(client, auth, i, "problem", "어떻게 하면 다르게 알릴까?")
    assert read(client, auth, i)["cards"] == []  # 풀 문제가 바뀌면 카드도 새로


def test_solutions_hang_under_the_problem_and_one_needs_no_choice(client, auth):
    i = planted(client, auth)["id"]
    assert add(client, auth, i, "ideas", "먼저").status_code == 400  # 풀 문제가 먼저다
    put(client, auth, i, "problem", "어떻게 하면 글을 덜 쓸까?")
    path = add(client, auth, i, "ideas", "사진으로 알리기").json()
    nodes = {n["text"]: n for n in client.get(f"/api/mindmaps/{path['map_id']}", headers=auth).json()["nodes"]}
    assert nodes["사진으로 알리기"]["parent_id"] == nodes["어떻게 하면 글을 덜 쓸까?"]["id"]
    assert texts(path, "pain") == []
    path = put(client, auth, i, "ideas").json()
    assert path["now"] is None and at(path, "solution")["pick"]["text"] == "사진으로 알리기"
    add(client, auth, i, "ideas", "짧은 영상")
    assert read(client, auth, i)["now"] == "ideas"  # 더 모으면 다시 좁힌다
    assert put(client, auth, i, "ideas").json()["now"] == "solution"
    assert put(client, auth, i, "solution", "모으지 않은 것").status_code == 400


def test_deleting_the_map_does_not_lose_what_was_gathered(client, auth):
    i = planted(client, auth)["id"]
    path = walk(client, auth, i, ("pain", "problem", "ideas"))
    client.delete(f"/api/mindmaps/{path['map_id']}", headers=auth)
    lost = read(client, auth, i)
    assert lost["map_id"] is None
    assert texts(lost, "pain") == texts(path, "pain") and texts(lost, "ideas") == texts(path, "ideas")
    again = add(client, auth, i, "pain", "새로 떠오른 것").json()
    assert again["map_id"] and texts(again, "pain") == [*texts(path, "pain"), "새로 떠오른 것"]
    assert texts(again, "ideas") == texts(path, "ideas")


def test_topic_from_a_map_continues_its_branches(client, auth):
    m = client.post("/api/mindmaps", json={"text": "학교"}, headers=auth).json()
    def node(parent, text):
        ns = client.post(f"/api/mindmaps/{m['id']}/nodes", json={"parent_id": parent, "text": text}, headers=auth).json()
        ns = ns.get("nodes") or client.get(f"/api/mindmaps/{m['id']}", headers=auth).json()["nodes"]
        return next(n["id"] for n in ns if n["text"] == text)

    topic = node(m["nodes"][0]["id"], "동아리 홍보")
    keep, leave = node(topic, "글쓰기가 힘들다"), node(topic, "포스터 비용")
    r = client.post(f"/api/mindmaps/{m['id']}/start", json={"node_id": topic, "keep_ids": [keep], "to": "discover"}, headers=auth).json()
    path = read(client, auth, r["idea"]["id"])
    assert texts(path, "pain") == ["글쓰기가 힘들다"] and path["map_id"] == m["id"] and leave


def test_what_was_said_becomes_branches():
    quote = "민지: 홍보는 어떻게 하지?\n준호: 작년엔 포스터를 붙였는데 아무도 안 봤어.\n민지: 글쎄."
    assert said(quote, "홍보는 어떻게 하지?") == ["작년엔 포스터를 붙였는데 아무도 안 봤어."]
    assert said(None, "홍보") == []


def test_trial_is_offered_only_with_a_reason(client, auth):
    from app.services.trial import read as shown

    assert shown({"risky": False, "why": "그냥", "tries": ["하나", "하나", 3]}) == {"why": "", "tries": ["하나"]}
    assert shown({"risky": "yes", "why": "그냥"})["why"] == ""
    m, item = open_item(client, auth)
    ask = lambda: client.post(f"/api/meeting-items/{item['id']}/trial", headers=auth)  # noqa: E731
    assert ask().status_code == 400  # 아직 못 정했다
    client.post(f"/api/meeting-items/{item['id']}/board/ideas/done", json={"line": "유료 앱을 만든다"}, headers=auth)
    got = ask().json()
    assert got["why"] and len(got["tries"]) == 3
    now = client.post(f"/api/meetings/{m['id']}/todos", json={"text": got["tries"][0]}, headers=auth).json()
    assert next(x for x in now["items"] if x["id"] == item["id"])["status"] == "ok"  # 정한 것은 그대로 정한 것
