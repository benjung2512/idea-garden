"""마인드맵: 글 읽기 규칙, 3단계 맞추기, 직접 만들기, 더블 다이아몬드로 넘어가기."""
import numpy as np
import pytest

from app.ml.embedder import FakeEmbedder
from app.services.mindmap import build_map
from app.services.mindmap.build import segment
from app.services.mindmap.parse import condense, mend_lines, name_of, sentences, split_turns
from app.services.mindmap.words import join_lines, split_spoken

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
    assert titles(build_map("비가 온다\n우산이 없다", None, embed)) == ["비가 옴", "우산이 없음"]
    assert build_map("   \n---\n", None, embed).children == []
    build_map("한 줄", None, embed)


def test_segment_keeps_order():
    v = np.array([[1, 0], [1, 0.1], [0, 1], [0.1, 1], [-1, 0], [-1, 0.1]], dtype=np.float32)
    assert segment(v, 3, 5) == [(0, 2), (2, 4), (4, 6)]


def test_condense():
    assert condense("비슷한 앱을 추천해줘") == "비슷한 앱을 추천"
    assert condense("상권에 대해 알려줘") == "상권"
    assert len(condense("가나다라 " * 30)) <= 41


# ---------------- 소제목이 없는 글 ----------------
ESSAY = """동아리에서 가장 힘들었던 건 신입 부원이 금방 나간다는 점이었다. 학기 초에는 마흔 명이 들어오는데 중간고사가 끝나면 열다섯 명만 남는다. 첫 모임이 어색하다.

회비를 걷는 일도 골치였다. 총무가 바뀔 때마다 파일이 사라졌다. 영수증도 없어진다.

공간도 부족하다. 공연 전에는 새벽에 줄을 선다.

무엇보다 인수인계가 안 된다. 졸업한 선배에게 전화해야 한다."""


def test_paragraphs_become_branches_named_by_first_sentence():
    root = build_map(ESSAY, "메모.txt", embed)
    assert titles(root) == ["신입 부원이 나감", "회비를 걷는 일도 골치", "공간도 부족함", "인수인계가 안 됨"]
    assert titles(root.children[1]) == ["총무가 바뀔 때마다 파일이 사라짐", "영수증도 없어짐"]
    # 큰 가지 이름이 된 문장은 작은 가지로 되풀이하지 않고 근거로 남는다
    assert "회비를 걷는 일도 골치였다" in root.children[1].units[0]


@pytest.mark.parametrize(
    "sentence, name",
    [
        ("근데 모르는 사람이랑 나누는 건 좀 어색하다", "모르는 사람이랑 나누는 건 좀 어색함"),
        ("같은 건물 사는 사람끼리 나눠 사면 좋을텐데", "같은 건물 사는 사람끼리 나눠 사기"),  # 바람
        ("그럼 학교 안에 무인 보관함을 두고 거래하면 어떨까?", "학교 안에 무인 보관함을 두고 거래하기"),
        ("돈 받고 태우면 불법일 수도 있다", "돈 받고 태우면 불법일 수도 있음"),  # 추측을 단정으로 바꾸지 않는다
        ("학교 예약 시스템은 일주일 전부터만 열려서 정기 모임 장소를 미리 정할 수 없다.", "정기 모임 장소를 정할 수 없음"),
        ("또한 개정판 문제도 있습니다.", "개정판 문제"),
        ("그리고 또 하나는 시간 문제인데 대학생들은 시험 기간이 되면 수업을 못 하잖아", "시간 문제"),
        ("배달음식이 결국 더 싸게 느껴진다", "배달음식이 결국 더 싸게 느껴짐"),
        ("보관 공간", "보관 공간"),
    ],
)
def test_sentence_to_short_name(sentence, name):
    assert name_of(sentence) == name


def test_names_stay_short_on_plain_text():
    root = build_map(ESSAY.replace("\n\n", " "), None, embed)
    every = [n.title for m in root.children for n in (m, *m.children)]
    assert len(root.children) >= 3 and all(0 < len(t) <= 25 for t in every)


def test_spoken_text_is_cut_into_sentences():
    said = "과외 앱들이 수수료를 너무 많이 떼 가지고 첫 달 수업료를 거의 다 가져가거든 그래서 선생님 입장에서는 남는 게 없어 그리고 프로필을 보면 다 비슷비슷해 학교 이름만 보고 고르게 돼"
    parts = split_spoken(said)
    assert len(parts) == 4 and " ".join(parts) == said
    assert split_spoken("사과와 배, 그리고 감을 샀다") == ["사과와 배, 그리고 감을 샀다"]


def test_answer_without_headings_is_grouped_by_paragraph():
    chat = f"나: 동아리 운영이 왜 어려울까\nChatGPT: {ESSAY}\n나: 해결할 방법은?\nChatGPT: 장부를 함께 쓴다. 기록을 남긴다."
    root = build_map(chat, None, embed)
    assert titles(root)[0] == "동아리 운영이 왜 어려울까"
    assert titles(root.children[0]) == ["신입 부원이 나감", "회비를 걷는 일도 골치", "공간도 부족함", "인수인계가 안 됨"]


def test_works_without_morpheme_analyzer(monkeypatch):
    monkeypatch.setattr("app.services.mindmap.words._tagger", lambda: None)  # 파이썬 3.13
    root = build_map(ESSAY, None, embed)
    assert len(root.children) == 4 and all(m.title for m in root.children)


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


# ---------------- 문장이 중간에 끊기지 않게 ----------------
@pytest.mark.parametrize(
    "said",
    [
        '다수의 응답자들이 "아! 이런 앱이 있으면 좋겠다"라고 답했다.',
        '다수의 응답자들이 "아... 이런 앱이 있으면 좋겠다"라고 답했다.',
        "다수의 응답자들이 “아. 이런 앱이 있으면 좋겠다.”라고 답했다.",
        '다수의 응답자들이 "아\n이런 앱이 있으면 좋겠다"라고 답했다.',
        '다수의 응답자들이 "아\n\n이런 앱이 있으면 좋겠다"라고 답했다.',  # 쪽이 바뀐 PDF
        '- 다수의 응답자들이 "아\n  이런 앱이 있으면 좋겠다"라고 답했다.',
    ],
)
def test_quoted_words_stay_in_one_branch(said):
    root = build_map(said + "\n- 가격은 무료를 원한다", None, embed)
    assert titles(root) == ["이런 앱이 있으면 좋겠음", "가격은 무료를 원함"]
    assert root.children[0].units == [" ".join(said.lstrip("- ").split())]  # 원문은 온전히 남는다


def test_lines_broken_by_page_width_are_joined():
    text = (
        "본 조사는 2026년 11월에 서울 소재 대학생 82명을 대상으로 온라인\n설문과 대면 인터뷰로 진행하였다. 응답자의 연령은 20대가\n"
        "가장 많았다. 다만 학교에서 단체로 제공한다면 쓰겠다는\n\n응답이 절반을 넘었다."
    )
    assert "\n" not in mend_lines(text)


def test_one_thought_per_line_is_not_joined():
    memo = "양파 세 개나 썩어서 버렸다\n돈 정산도 귀찮고\n글씨가 작아서 앱을 못 쓴다\n키오스크 앞에서 그냥 나오신 적도 있음\n창업 동아리에서 지원금 받은 팀\n팀원은 어떻게 구했는지\n\"그냥 해 봐라\" 같은 말 말고\n교수님"
    assert mend_lines(memo) == memo
    outline = "# 조사 결과의\n- 가격은\n- 기능을\n## 다음"
    assert mend_lines(outline) == outline


def test_two_quoted_sentences_and_stray_quote():
    assert sentences('"좋아요." 그는 웃었다. "글쎄. 굳이?"라고 말한 사람도 있다.') == ['"좋아요." 그는 웃었다.', '"글쎄. 굳이?"라고 말한 사람도 있다.']
    root = build_map('화면은 13" 크기다. 무게는 가볍다.\n값은 비싸다.', None, embed)
    assert len(root.children) == 3  # 짝이 없는 따옴표가 뒤 문장을 삼키지 않는다


@pytest.mark.parametrize(
    "before, after, joined",
    [
        ("온라인 설문과 대면 인터", "뷰로 진행", "온라인 설문과 대면 인터뷰로 진행"),
        ("관심이 높게 나", "타났다", "관심이 높게 나타났다"),
        ("어디에 적었", "는지 모른다", "어디에 적었는지 모른다"),
        ("온라인", "설문과", "온라인 설문과"),
        ("할 수", "있다", "할 수 있다"),
        ("쓰겠다는", "응답이", "쓰겠다는 응답이"),
    ],
)
def test_join_lines_inside_or_between_words(before, after, joined):
    assert join_lines(before, after) == joined
