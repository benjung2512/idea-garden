"""마인드맵: 글 읽기 규칙, 3단계 맞추기, 직접 만들기, 더블 다이아몬드로 넘어가기."""
import numpy as np
import pytest

from app.ml.embedder import FakeEmbedder
from app.services.mindmap import build_map
from app.services.mindmap.build import segment
from app.services.mindmap.parse import condense, split_turns

CHAT = """나의 말:
자취하는데 옷 관리가 너무 어려워. 한 번 입은 옷을 어디 둬야 할지 모르겠어.
ChatGPT의 말:
좋은 질문이에요!

### 1. 보관 공간
- **중간 지대**: 옷장과 빨래통 사이의 공간이 필요해요.
### 2. 세탁 시점
- 소재마다 권장 횟수가 달라요.

원하시면 더 정리해 드릴까요?
나의 말:
응 계속해줘
ChatGPT의 말:
1. 착용 횟수 기록
   - 사진으로 등록
2. 세탁 알림
나의 말:
비슷한 앱을 알려줘
ChatGPT의 말:
**에이클로젯**
옷장을 정리해요.
질문: 써 본 게 있나요?

**런드리고**
세탁을 맡겨요.
"""


def embed(texts):
    return np.asarray(FakeEmbedder().embed(texts), dtype=np.float32)


def titles(n):
    return [c.title for c in n.children]


def depth(n):
    return 1 + max((depth(c) for c in n.children), default=0)


def test_chat_becomes_question_branches():
    root = build_map(CHAT, "chat.txt", embed)
    assert len(root.children) == 2  # "응 계속해줘"는 앞 가지에 붙는다
    clothes, apps = root.children
    assert titles(clothes) == ["보관 공간", "세탁 시점", "착용 횟수 기록", "세탁 알림"]
    assert titles(apps) == ["에이클로젯", "런드리고"]  # AI 답 속 "질문:"은 내 말로 보지 않는다
    assert clothes.who == "me" and apps.children[0].who == "ai"
    everything = str(root)
    assert "좋은 질문" not in everything and "원하시면" not in everything


@pytest.mark.parametrize(
    "text",
    [
        "You said:\n버스 앱\nChatGPT said:\n- 도착 시간\n- 혼잡도",
        "**User:** 버스 앱\n\n**Claude:** \n- 도착 시간\n- 혼잡도",
        "## User\n버스 앱\n## Assistant\n- 도착 시간\n- 혼잡도",
        "Q: 버스 앱\nA: \n- 도착 시간\n- 혼잡도",
    ],
)
def test_role_label_styles(text):
    root = build_map(text, None, embed)
    assert root.title == "버스 앱"
    assert titles(root) == ["도착 시간", "혼잡도"]


def test_not_a_chat_when_only_one_side():
    assert split_turns("나: 혼잣말\n나: 또 혼잣말")[1] == []


def test_headings_kept_and_deeper_levels_folded():
    text = "# 자취 가이드\n## 집\n### 예산\n월세를 본다.\n#### 관리비\n꼭 확인한다.\n### 동네\n## 살림\n- 청소\n- 빨래\n```\ncode()\n```"
    root = build_map(text, "a.md", embed)
    assert root.title == "자취 가이드"
    assert titles(root) == ["집", "살림"]
    assert titles(root.children[0]) == ["예산", "동네"]
    assert "관리비" in root.children[0].children[0].units[0]
    assert "code()" not in str(root)
    assert depth(root) == 3


def test_long_plain_text_fits_three_levels_and_loses_nothing():
    lines = [f"{topic} {i}번째 이야기를 길게 적는다" for topic in ("버스 정류장", "학생 식당", "팀 프로젝트", "도서관 자리") for i in range(8)]
    root = build_map("\n".join(lines), "메모.txt", embed)
    assert 3 <= len(root.children) <= 7
    assert depth(root) == 3
    dump = str(root)
    assert all(line in dump for line in lines)


def test_many_questions_grouped_to_seven_or_less():
    text = "\n".join(f"User: {i}번 주제는 무엇인가\nAI: 답은 {i}이다. 이유도 {i}이다." for i in range(20))
    root = build_map(text, None, embed)
    assert len(root.children) <= 7 and depth(root) == 3


def test_short_and_odd_inputs():
    assert titles(build_map("비가 온다\n우산이 없다", None, embed)) == ["비가 온다", "우산이 없다"]
    assert build_map("   \n---\n", None, embed).children == []
    build_map("한 줄", None, embed)


def test_segment_keeps_order():
    v = np.array([[1, 0], [1, 0.1], [0, 1], [0.1, 1], [-1, 0], [-1, 0.1]], dtype=np.float32)
    assert segment(v, 3, 5) == [(0, 2), (2, 4), (4, 6)]


def test_condense():
    assert condense("비슷한 앱을 추천해줘") == "비슷한 앱을 추천"
    assert condense("상권에 대해 알려줘") == "상권"
    assert len(condense("가나다라 " * 30)) <= 41


# ---------------- API ----------------
def make(client, auth, text="옷 관리"):
    return client.post("/api/mindmaps", json={"text": text}, headers=auth).json()


def add(client, auth, m, parent, text):
    r = client.post(f"/api/mindmaps/{m['id']}/nodes", json={"parent_id": parent, "text": text}, headers=auth)
    assert r.status_code == 200, r.text
    return next(n["id"] for n in r.json()["nodes"] if n["text"] == text)


def test_manual_map_edit_move_delete(client, auth):
    m = make(client, auth)
    root = m["nodes"][0]["id"]
    a = add(client, auth, m, root, "보관")
    b = add(client, auth, m, a, "의자에 쌓임")
    c = add(client, auth, m, root, "세탁")
    r = client.patch(f"/api/mindmap-nodes/{b}", json={"parent_id": c, "text": "의자에 쌓인다"}, headers=auth).json()
    moved = next(n for n in r["nodes"] if n["id"] == b)
    assert moved["parent_id"] == c and moved["text"] == "의자에 쌓인다"
    assert client.patch(f"/api/mindmap-nodes/{c}", json={"parent_id": b}, headers=auth).status_code == 400  # 자기 아래로
    assert client.delete(f"/api/mindmap-nodes/{root}", headers=auth).status_code == 400
    left = client.delete(f"/api/mindmap-nodes/{c}", headers=auth).json()["nodes"]
    assert {n["id"] for n in left} == {root, a}
    assert client.get("/api/mindmaps", headers=auth).json()[0]["node_count"] == 2
    assert client.delete(f"/api/mindmaps/{m['id']}", headers=auth).status_code == 204
    assert client.get("/api/mindmaps", headers=auth).json() == []


def test_map_from_idea_is_reused_and_starts_that_idea(client, auth):
    idea = client.post("/api/ideas", json={"raw_text": "옷을 둘 곳이 없다"}, headers=auth).json()
    m = client.post("/api/mindmaps", json={"idea_id": idea["id"]}, headers=auth).json()
    assert client.post("/api/mindmaps", json={"idea_id": idea["id"]}, headers=auth).json()["id"] == m["id"]
    root = m["nodes"][0]["id"]
    kept = add(client, auth, m, root, "의자에 쌓인다")
    add(client, auth, m, root, "안 가져갈 생각")
    body = {"node_id": root, "keep_ids": [kept]}
    r = client.post(f"/api/mindmaps/{m['id']}/start", json=body, headers=auth).json()
    assert r["idea"]["id"] == idea["id"] and r["idea"]["growing_since"] and r["definition_id"] is None
    client.post(f"/api/mindmaps/{m['id']}/start", json=body, headers=auth)  # 두 번 눌러도 카드는 그대로
    cards = client.get(f"/api/ideas/{idea['id']}/cards", headers=auth).json()
    assert sorted(c["text"] for c in cards) == ["옷을 둘 곳이 없다", "의자에 쌓인다"]


def test_skip_first_diamond(client, auth):
    m = client.post("/api/mindmaps/from-text", json={"text": CHAT, "file_name": "chat.txt"}, headers=auth).json()
    topic = next(n for n in m["nodes"] if n["parent_id"] == m["nodes"][0]["id"])
    kids = [n for n in m["nodes"] if n["parent_id"] == topic["id"]]
    url = f"/api/mindmaps/{m['id']}/start"
    body = {"node_id": topic["id"], "keep_ids": [k["id"] for k in kids[:2]], "to": "develop"}
    assert client.post(url, json=body, headers=auth).status_code == 400  # 어떤 문제를 풀지 없으면 안 됨
    r = client.post(url, json={**body, "hmw_text": "어떻게 하면 옷 둘 곳을 만들까?"}, headers=auth)
    assert r.status_code == 200, r.text
    idea = r.json()["idea"]
    assert idea["raw_text"] == topic["text"] and idea["definition_count"] == 1
    d = client.get(f"/api/definitions?idea_id={idea['id']}", headers=auth).json()[0]
    assert d["id"] == r.json()["definition_id"] and d["source"] == "mindmap" and kids[0]["text"] in d["insight"]
    # 발전 단계가 그대로 이어진다
    assert client.post(f"/api/definitions/{d['id']}/widen", headers=auth).status_code == 200
    assert client.post(f"/api/definitions/{d['id']}/solutions", json={"text": "행거"}, headers=auth).status_code == 200
    assert client.get(f"/api/definitions/{d['id']}/feed", headers=auth).status_code == 200
    # 첫 번째 다이아로 돌아가도 카드와 묶음이 있다
    cards = client.get(f"/api/ideas/{idea['id']}/cards", headers=auth).json()
    assert len(cards) == 3 and {c["source"] for c in cards} == {"user", "ai"}
    assert len(client.get(f"/api/ideas/{idea['id']}/clusters", headers=auth).json()[0]["card_ids"]) == 3
    # 가져온 카드를 지워도 마인드맵은 열린다
    client.delete(f"/api/cards/{cards[0]['id']}", headers=auth)
    assert client.get(f"/api/mindmaps/{m['id']}", headers=auth).status_code == 200


def test_other_users_cannot_touch(client, auth):
    m = make(client, auth)
    root = m["nodes"][0]["id"]
    t = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "남", "consent_ai_transfer": True}).json()["token"]
    h = {"Authorization": f"Bearer {t}"}
    assert client.get(f"/api/mindmaps/{m['id']}", headers=h).status_code == 404
    assert client.patch(f"/api/mindmap-nodes/{root}", json={"text": "x"}, headers=h).status_code == 404
    assert client.post(f"/api/mindmaps/{m['id']}/start", json={"node_id": root}, headers=h).status_code == 404
    assert client.post("/api/mindmaps/from-text", json={"text": "  "}, headers=h).status_code == 400
