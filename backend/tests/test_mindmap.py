"""마인드맵: 글 읽기 규칙, 3단계 맞추기, 직접 만들기, 더블 다이아몬드로 넘어가기."""
import asyncio

import numpy as np
import pytest
from sqlalchemy import select

from app.core.db import get_db
from app.llm.client import AllProvidersFailed
from app.ml.embedder import FakeEmbedder
from app.models import MindmapNode, QuestionLog
from app.services.extract import spoken
from app.services.mindmap import build_map, details, keywords, problems, words
from app.services.mindmap.build import segment
from app.services.mindmap.parse import Node, condense, mark_headings, mend_lines, name_of, sentences, split_turns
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


# ---------------- 소제목이 없는 글 ----------------
ESSAY = """동아리에서 가장 힘들었던 건 신입 부원이 금방 나간다는 점이었다. 학기 초에는 마흔 명이 들어오는데 중간고사가 끝나면 열다섯 명만 남는다. 첫 모임이 어색하다.

회비를 걷는 일도 골치였다. 총무가 바뀔 때마다 파일이 사라졌다. 영수증도 없어진다.

공간도 부족하다. 공연 전에는 새벽에 줄을 선다.

무엇보다 인수인계가 안 된다. 졸업한 선배에게 전화해야 한다."""
# 문장은 줄이더라도 임자말과 풀이말을 갖춘 문장으로 남긴다
ESSAY_MAINS = ["동아리에서 가장 힘들었던 건 신입 부원이 금방 나간다는 점이었다", "회비를 걷는 일도 골치였다", "공간도 부족하다", "인수인계가 안 된다"]


def test_paragraphs_become_branches_named_by_first_sentence():
    root = build_map(ESSAY, "메모.txt", embed)
    assert titles(root) == ESSAY_MAINS
    assert titles(root.children[1]) == ["총무가 바뀔 때마다 파일이 사라졌다", "영수증도 없어진다"]
    # 큰 가지 이름이 된 문장은 작은 가지로 되풀이하지 않고, 줄였으면 원문을 근거로 남긴다
    assert root.children[3].units == ["무엇보다 인수인계가 안 된다."]


@pytest.mark.parametrize(
    "sentence, name",
    [
        ("근데 모르는 사람이랑 나누는 건 좀 어색하다", "모르는 사람이랑 나누는 건 좀 어색하다"),
        ("같은 건물 사는 사람끼리 나눠 사면 좋을텐데", "같은 건물 사는 사람끼리 나눠 사면 좋을텐데"),  # 바람을 사실로 바꾸지 않는다
        ("그럼 학교 안에 무인 보관함을 두고 거래하면 어떨까?", "학교 안에 무인 보관함을 두고 거래하면 어떨까?"),
        ("돈 받고 태우면 불법일 수도 있다", "돈 받고 태우면 불법일 수도 있다"),  # 추측을 단정으로 바꾸지 않는다
        ("학교 예약 시스템은 일주일 전부터만 열려서 정기 모임 장소를 미리 정할 수 없다.", "학교 예약 시스템은 일주일 전부터만 열려서 정기 모임 장소를 미리 정할 수 없다"),
        ("또한 개정판 문제도 있습니다.", "개정판 문제도 있습니다"),
        ("그리고 또 하나는 시간 문제인데 대학생들은 시험 기간이 되면 수업을 못 하잖아", "시간 문제"),
        ("배달음식이 결국 더 싸게 느껴진다", "배달음식이 결국 더 싸게 느껴진다"),
        ("돈 정산도 귀찮고", "돈 정산도 귀찮음"),  # 맺지 않은 말만 닫는다
        ("실제로 쓴 돈이 얼마인지", "실제로 쓴 돈이 얼마인지"),
        ("보관 공간", "보관 공간"),
        # 길면 앞 마디와 꾸밈말을 덜고, 무엇이 어떻다는 뼈대는 남긴다
        ("우리 가게는 손님이 몰리는 점심에 줄이 길어지는 것을 막기 위해, 미리 주문을 받아 두고 순서가 되면 문자로 알려 주는 방식을 쓴다.",
         "우리 가게는 주문을 받아 두고 순서가 되면 문자로 알려 주는 방식을 쓴다"),
        ("이를 통해 신청 수(주간 기준)를 늘린다.", "신청 수를 늘린다"),
    ],
)
def test_sentence_to_short_name(sentence, name):
    assert name_of(sentence) == name


def test_names_stay_short_on_plain_text():
    root = build_map(ESSAY.replace("\n\n", " "), None, embed)
    every = [n.title for m in root.children for n in (m, *m.children)]
    assert len(root.children) >= 3 and all(0 < len(t) <= 50 for t in every)


def test_spoken_text_is_cut_into_sentences():
    said = "과외 앱들이 수수료를 너무 많이 떼 가지고 첫 달 수업료를 거의 다 가져가거든 그래서 선생님 입장에서는 남는 게 없어 그리고 프로필을 보면 다 비슷비슷해 학교 이름만 보고 고르게 돼"
    parts = split_spoken(said)
    assert len(parts) == 4 and " ".join(parts) == said
    assert split_spoken("사과와 배, 그리고 감을 샀다") == ["사과와 배, 그리고 감을 샀다"]


def test_answer_without_headings_is_grouped_by_paragraph():
    chat = f"나: 동아리 운영이 왜 어려울까\nChatGPT: {ESSAY}\n나: 해결할 방법은?\nChatGPT: 장부를 함께 쓴다. 기록을 남긴다."
    root = build_map(chat, None, embed)
    assert titles(root)[0] == "동아리 운영이 왜 어려울까"
    assert titles(root.children[0]) == ESSAY_MAINS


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


def undo(client, auth, m):
    r = client.post(f"/api/mindmaps/{m['id']}/undo", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def test_undo_goes_back_step_by_step(client, auth):
    m = client.post("/api/mindmaps/from-text", json={"text": CHAT}, headers=auth).json()
    assert m["undo"] is None
    root = m["nodes"][0]["id"]
    a, b = [n for n in m["nodes"] if n["parent_id"] == root][:2]
    seen = [m]
    add(client, auth, m, a["id"], "새 생각")
    seen.append(client.get(f"/api/mindmaps/{m['id']}", headers=auth).json())
    for call, url, body in [
        ("PATCH", a["id"], {"text": "고친 말"}),
        ("PATCH", b["id"], {"parent_id": a["id"]}),
        ("DELETE", a["id"], None),  # 옮겨 온 가지와 새 가지까지 함께
    ]:
        seen.append(client.request(call, f"/api/mindmap-nodes/{url}", json=body, headers=auth).json())
    assert [s["undo"] for s in seen] == [None, "add", "edit", "move", "delete"]
    for before in reversed(seen[:-1]):
        assert undo(client, auth, m) == before  # 말·근거·출처·자리·번호까지 그대로
    assert client.post(f"/api/mindmaps/{m['id']}/undo", headers=auth).status_code == 400


def test_undo_keeps_topics_and_survives_deleted_cards(client, auth):
    m = make(client, auth)
    n = add(client, auth, m, m["nodes"][0]["id"], "보관")
    client.patch(f"/api/mindmap-nodes/{n}", json={"text": "보관할 곳"}, headers=auth)
    idea = client.post(f"/api/mindmaps/{m['id']}/start", json={"node_id": n}, headers=auth).json()["idea"]
    back = undo(client, auth, m)["nodes"][1]
    assert back["text"] == "보관" and back["idea_id"] == idea["id"]  # 고치기만 되돌아간다
    client.delete(f"/api/mindmap-nodes/{n}", headers=auth)
    assert client.delete(f"/api/cards/{back['card_id']}", headers=auth).status_code == 204
    back = undo(client, auth, m)["nodes"][1]
    assert back["text"] == "보관" and back["idea_id"] == idea["id"] and back["card_id"] is None


def test_undo_keeps_only_recent_changes(client, auth):
    m = make(client, auth)
    for i in range(22):
        add(client, auth, m, m["nodes"][0]["id"], f"생각 {i}")
    for _ in range(20):
        left = undo(client, auth, m)
    assert left["undo"] is None and [n["text"] for n in left["nodes"][1:]] == ["생각 0", "생각 1"]
    assert client.delete(f"/api/mindmaps/{m['id']}", headers=auth).status_code == 204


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
    assert client.post(f"/api/mindmaps/{m['id']}/undo", headers=h).status_code == 404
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
    assert titles(root) == [" ".join(said.lstrip("- ").rstrip(".").split()), "가격은 무료를 원한다"]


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


# ---------------- 번호 붙은 절 제목과 긴 문단으로 된 문서 ----------------
def paragraph(topic, n=4):
    return " ".join(f"{topic}에 대해 {i}번째로 확인한 사실을 자세하게 적어 둔다." for i in range(1, n))


SECTIONS = ["빵집을 열게 된 배경 이야기", "다른 가게와 비교한 차별점, 남은 문제", "돈을 버는 계획"]


def report(number, gap="\n\n"):
    """절마다 문단 넷. 문단 사이에는 빈 줄이 없다."""
    return "\n\n\n".join(
        number(k) + title + gap + "\n".join(paragraph(f"{'가나다'[k]}구역 {p}번 가게") for p in range(4)) for k, title in enumerate(SECTIONS)
    )


@pytest.mark.parametrize("number", [lambda k: f"{k + 1}. ", lambda k: "- ", lambda k: ""], ids=["번호", "글머리표", "표시 없음"])
@pytest.mark.parametrize("gap", ["\n\n", "\n\n\n\n"])
def test_section_titles_become_mains_and_paragraphs_subs(number, gap):
    root = build_map(report(number, gap), None, embed)
    assert titles(root) == SECTIONS
    for k, main in enumerate(root.children):
        assert len(main.children) == 4  # 줄이 바뀐 긴 문단은 저마다 작은 가지
        assert all(paragraph(f"{'가나다'[k]}구역 {p}번 가게")[-20:] in str(main.children[p]) for p in range(4))


def test_draft_tags_are_not_mains():
    text = report(lambda k: f"{k + 1}. ").replace("이야기\n\n", "이야기\n\n<초안>\n").replace("문제\n\n", "문제\n\n<고친 글>\n")
    root = build_map(text, None, embed)
    assert titles(root) == SECTIONS and len(root.children[0].children) == 4
    assert mark_headings("<초안>\n비가 온다\n우산이 없다") == "\n비가 온다\n우산이 없다"


def test_memo_lines_are_not_headings():
    memo = "창업 지원금 받은 팀\n\n서류 준비 기간\n\n교수님 추천서"
    assert mark_headings(memo) == memo


def test_text_outside_headings_is_kept():
    root = build_map("- 우유\n- 달걀\n\n" + paragraph("장보기", 6), None, embed)
    assert "5번째로 확인한" in str(root) and len(root.children) == 3


def test_unquoted_exclamation_stays_in_sentence():
    said = "비가 올 때 아! 우산이 필요하다고 느낀다. 어떻게 하지? 라는 생각이 든다."
    assert sentences(said) == ["비가 올 때 아! 우산이 필요하다고 느낀다.", "어떻게 하지? 라는 생각이 든다."]


def test_names_are_not_keyword_lists():
    root = build_map(report(lambda k: ""), None, embed)
    everything = [n.title for m in root.children for n in (m, *m.children)]
    assert not any(" · " in t for t in everything)
    assert all(t.count("‘") == t.count("’") and t.count("“") == t.count("”") for t in everything)


# ---------------- 항목 수 줄이기와 핵심 키워드 ----------------
def test_long_document_stays_small():
    long = "\n\n".join(f"{k + 1}. {t}\n\n" + "\n".join(paragraph(f"{t[:2]} {p}번 가게") for p in range(12)) for k, t in enumerate(SECTIONS))
    root = build_map(long, None, embed)
    assert titles(root) == SECTIONS and all(3 <= len(m.children) <= 4 for m in root.children)
    assert "11번 가게에 대해 3번째로" in str(root)  # 묶여도 원문은 근거에 남는다


def ai_map(*branches):
    root = build_map(ESSAY, None, embed)
    keywords.apply(root, {"branches": [dict(zip(("id", "keyword", "important"), b)) for b in branches]})
    return root


def test_keywords_replace_sentences_and_keep_them_as_notes():
    root = ai_map(("1", "신입 부원 이탈", True), ("2", "회비 걷는 일", True), ("9-9", "없는 가지", True))
    assert titles(root)[:2] == ["신입 부원 이탈", "회비 걷는 일"]
    assert "신입 부원이 금방 나간다는" in root.children[0].units[0]


@pytest.mark.parametrize("bad", ["블록체인 투자", "항목 내용", "신입 부원이 금방 나간다", "가" * 30, "", None, 3])
def test_unusable_keyword_is_ignored(bad):  # 원문에 없는 말, 문장, 너무 긴 말
    assert titles(ai_map(("1", bad, True)))[0] == ESSAY_MAINS[0]


def test_minor_branches_fold_into_notes_but_two_remain():
    root = build_map(report(lambda k: f"{k + 1}. "), None, embed)
    before = titles(root.children[0])
    keywords.apply(root, {"branches": [{"id": "1-4", "keyword": "", "important": False}]})
    assert titles(root.children[0]) == before[:3] and before[3] in root.children[0].units[0]
    keywords.apply(root, {"branches": [{"id": f"1-{i}", "keyword": "", "important": False} for i in (1, 2)]})
    assert len(root.children[0].children) == 3


def test_private_details_are_not_sent():
    root = build_map("연락은 010-1234-5678 로 한다\n메일은 kim@example.com 이다\n신청서는 https://example.com/a 에 있다", None, embed)
    sent = keywords.outline(root)
    assert "1234" not in sent and "example" not in sent and "(전화번호)" in sent


def from_text(client, auth, **body):
    r = client.post("/api/mindmaps/from-text", json={"text": ESSAY, **body}, headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


def test_ai_is_called_only_when_chosen(client, auth, monkeypatch):
    sent = []
    llm = client.app.state.app_state.llm
    real = llm.generate

    async def spy(prompt, *a):
        sent.append(prompt)
        return await real(prompt, *a)

    monkeypatch.setattr(llm, "generate", spy)
    plain = from_text(client, auth)
    assert not sent and plain["notice"] is None
    named = from_text(client, auth, use_ai=True)
    # 가지가 몇 개든 한 번, 문장으로 남은 가지가 있으면 그것만 한 번 더
    assert [p.prompt_id for p in sent] == ["map_keywords", "map_shorten"] and named["notice"] is None
    mains = [n for n in named["nodes"] if n["parent_id"] == named["nodes"][0]["id"]]
    assert all(len(n["text"]) <= 20 and n["note"] for n in mains)


def ask_focuses(client, auth, **body):
    r = client.post("/api/mindmaps/focuses", json={"text": ESSAY, **body}, headers=auth)
    assert r.status_code == 200, r.text
    return r.json()["focuses"]


def kids_of_mains(m):
    root = m["nodes"][0]["id"]
    return [[n["text"] for n in m["nodes"] if n["parent_id"] == main["id"]] for main in m["nodes"] if main["parent_id"] == root]


@pytest.mark.parametrize("use_ai", [True, False])
def test_focuses_cover_every_branch_and_reading_happens_once(client, auth, monkeypatch, use_ai):
    from app.api import mindmaps

    reads = []
    monkeypatch.setattr(mindmaps, "build_map", lambda *a: reads.append(1) or build_map(*a))
    monkeypatch.setattr(mindmaps, "recent", mindmaps.RecentTrees())
    found = ask_focuses(client, auth, use_ai=use_ai)
    assert 2 <= len(found) <= 4 and sorted(i for f in found for i in f["ids"]) == [str(i + 1) for i in range(len(ESSAY_MAINS))]
    m = from_text(client, auth, use_ai=use_ai, focuses=found, focus=found[0]["label"])
    assert len(reads) == 1  # 고른 뒤 같은 글을 다시 읽지 않는다
    root = m["nodes"][0]["id"]
    assert [n["text"] for n in m["nodes"] if n["parent_id"] == root] == [f["label"] for f in found]  # 본 그대로 큰 가지가 된다
    assert all(kids_of_mains(m))  # 고르지 않은 쪽에도 가지가 있다
    assert client.post("/api/mindmaps/focuses", json={"text": " "}, headers=auth).status_code == 400


def test_focuses_fall_back_when_ai_fails(client, auth, monkeypatch):
    async def fail(*a, **k):
        raise AllProvidersFailed(["429"])

    monkeypatch.setattr(client.app.state.app_state.llm, "generate", fail)
    found = ask_focuses(client, auth, use_ai=True)
    assert found == ask_focuses(client, auth) and found[0]["label"].startswith(ESSAY_MAINS[0])


def test_bad_focuses_are_dropped():
    root = Node("가게", children=[Node("손님"), Node("이용료"), Node("경쟁")])
    data = {"focuses": [{"label": "누가 오나", "ids": ["1"]}, {"label": "돈 이야기", "ids": ["1", "2", "9"]}, {"label": "항목", "ids": ["3"]}, "x"]}
    assert keywords.focuses(root, data, []) == [
        {"label": "누가 오나", "about": "손님", "ids": ["1"]}, {"label": "돈 이야기", "about": "이용료 · 경쟁", "ids": ["2", "3"]},  # 빠뜨린 경쟁은 앞 장 곁으로
    ]
    assert [f["label"] for f in keywords.focuses(root, None, [[1, 2], [3]])] == ["손님 · 이용료", "경쟁"]
    assert keywords.focuses(root, None, [[1, 2, 3]]) == []


def test_ai_log_does_not_keep_the_text(client, auth):
    m = from_text(client, auth, use_ai=True)
    db = next(get_db())
    try:
        row = db.scalar(select(QuestionLog).where(QuestionLog.question_type == "map_keywords"))
        assert row.target_id == m["id"] and "부원" not in row.context_summary
    finally:
        db.close()


def test_map_is_made_even_if_ai_fails(client, auth, monkeypatch):
    async def fail(*a, **k):
        raise AllProvidersFailed(["429"])

    monkeypatch.setattr(client.app.state.app_state.llm, "generate", fail)
    m = from_text(client, auth, use_ai=True)
    assert "AI가 바빠서" in m["notice"] and ESSAY_MAINS[0] in [n["text"] for n in m["nodes"]]


def test_map_is_made_even_if_ai_is_slow(client, auth, monkeypatch):
    async def slow(*a, **k):
        await asyncio.sleep(5)

    state = client.app.state.app_state
    monkeypatch.setattr(state.llm, "generate", slow)
    monkeypatch.setattr(state.settings, "mindmap_ai_wait_sec", 0.05)
    assert from_text(client, auth, use_ai=True)["notice"]


# ---------------- 표와 뜻 없는 이름 ----------------
TABLES = """빵집 계획서

가게 요약

| 항목 | 내용 |
|---|---|
| 가게 이름 | 새벽에 문을 여는 골목 빵집 |
| 수익 모델 | 동네 카페에 매일 아침 식빵을 납품하고 받는 월 이용료 |

가게의 위치

큰길 대신 버스 정류장 옆 골목에 자리를 잡는다.

준비 순서

| 단계 | 상태 | 빵집이 할 일 |
| 1단계 | 자리 찾기 | 골목마다 아침에 지나가는 사람 수를 세어 본다 |
| 2단계 | 시험 판매 | 주말 장터에서 세 가지 빵을 팔아 본다 |
"""


def test_table_rows_become_branches_without_header_words():
    root = build_map(TABLES, "빵집 계획서.pdf", embed)
    assert root.title == "빵집 계획서"
    assert titles(root) == ["가게 요약", "가게의 위치", "준비 순서"]
    assert titles(root.children[0]) == ["가게 이름", "수익 모델"]
    assert "식빵을 납품하고" in root.children[0].children[1].units[0]
    assert titles(root.children[2]) == ["1단계 자리 찾기", "2단계 시험 판매"]
    everything = str(root)
    assert "항목" not in everything and "골목에 자리를 잡는다" in everything


def test_names_without_meaning_or_repeating_the_top_are_dropped():
    text = "# 빵집 계획서\n## 가게 요약\n- 빵집 계획서\n- 가게 요약\n- 항목 내용\n- 새벽에 문을 연다\n- 단골이 많다\n## 준비\n- 자리 찾기\n- 시험 판매"
    root = build_map(text, None, embed)
    assert titles(root.children[0]) == ["새벽에 문을 연다", "단골이 많다"]


def test_numbers_table_without_header_keeps_every_row():
    root = build_map("| 봄 | 120 |\n| 여름 | 80 |\n| 가을 | 95 |", None, embed)
    assert titles(root) == ["봄", "여름", "가을"]


# ---------------- 장이 많은 문서 ----------------
CHAPTERS = "# 빵집 계획서\n\n" + "\n\n".join(
    f"## {t}\n\n{t}에 대한 머리말이다. 둘째 문장도 적어 둔다.\n\n### {t} 가\n\n가의 이야기다.\n\n### {t} 나\n\n나의 이야기다."
    for t in ("문제", "해결", "시제품", "기술", "시장", "경쟁", "강점", "전략", "계획")
) + "\n\n## 출처\n\n1. 제빵 통계, 2025\n2. 상권 조사, 2024"


def test_written_chapters_are_not_joined():
    root = build_map(CHAPTERS, "a.pdf", embed)
    assert root.title == "빵집 계획서"
    assert titles(root) == ["문제", "해결", "시제품", "기술", "시장", "경쟁", "강점", "전략", "계획"]  # 출처는 생각이 아니다


def test_chapters_go_under_themes_with_their_contents():
    root = build_map(CHAPTERS.replace("## 문제", "## 가게 요약", 1), "a.pdf", embed)
    said = {"focuses": [{"label": "빵과 기술", "ids": ["2", "3", "4"]}, {"label": "손님과 경쟁", "ids": ["1", "5", "6"]}, {"label": "앞으로", "ids": ["8", "9"]}]}
    found = keywords.focuses(root, said, [])
    assert [f["ids"] for f in found] == [["2", "3", "4"], ["5", "6", "7"], ["8", "9"]]  # 요약은 빼고, 빠뜨린 7은 6 곁으로
    assert keywords.gather(root, [(f["label"], f["ids"]) for f in found])
    assert titles(root) == ["빵과 기술", "손님과 경쟁", "앞으로"]
    assert titles(root.children[0]) == ["해결", "시제품", "기술"] and depth(root) == 3
    assert "- 해결 가" in root.children[0].children[0].units[0] and "- 해결 나" in root.children[0].children[0].units[0]  # 네 번째 층은 세부 내용으로
    assert "가게 요약" in root.units[0]
    data = {"branches": [{"id": "1", "keyword": "시제품", "important": True}, {"id": "1-1", "keyword": "해결 가의 이야기", "important": False}]}
    keywords.apply(root, data, themed=True)
    assert root.children[0].title == "빵과 기술"  # 사용자가 본 이름은 그대로
    assert titles(root.children[0]) == ["해결 가의 이야기", "시제품", "기술"]  # 덜 중요하다고 해도 장을 통째로 접지 않는다


def test_theme_of_one_chapter_adds_no_level():
    root = Node("가게", children=[Node("손님", children=[Node("새벽"), Node("저녁")]), Node("이용료", units=["매달 받는다."])])
    assert keywords.gather(root, [("누가 오나", ["1"]), ("돈", ["2"])])
    assert titles(root) == ["누가 오나", "돈"] and titles(root.children[0]) == ["새벽", "저녁"]
    assert "손님" in root.children[0].units[0]
    assert not keywords.gather(root, [("모두", ["1", "2"])]) and len(root.children) == 2


@pytest.mark.parametrize("keyword,ok", [("숙성 4단계 분류", True), ("4단계 굽기 순환", False), ("5단계 분류", False), ("분류와 굽기", True)])
def test_numbers_must_count_the_same_thing(keyword, ok):
    n = Node("해결", units=["숙성을 4단계 분류로 나누고 굽는다.\n분류와 굽기 순환을 다섯 번 잇는다."])
    root = Node("빵", children=[n])
    keywords.apply(root, {"branches": [{"id": "1", "keyword": keyword, "important": True}]})
    assert (n.title == keyword) is ok


def test_joined_branches_show_what_is_inside():
    sub = Node("고객 · 수익", units=["- 고객\n  학교와 회사\n- 수익\n  학교 단위 연간 이용권\n- 경로\n  - 시범\n    작은 학교부터 연다"])
    line = keywords.outline(Node("가게", children=[Node("전략", children=[sub])])).split("\n")[1]
    assert "고객: 학교와 회사 / 수익: 학교 단위 연간 이용권 / 경로: 작은 학교부터 연다" in line


def test_both_sides_of_a_comparison_are_shown():
    sub = Node("비교", units=["- 가격\n  옆집: 삼천 원\n  우리 집: 이천 원\n- 시간\n  옆집: 아침\n  우리 집: 새벽"])
    line = keywords.outline(Node("가게", children=[Node("경쟁", children=[sub])])).split("\n")[1]
    assert "가격: 옆집: 삼천 원 ↔ 우리 집: 이천 원 / 시간: 옆집: 아침 ↔ 우리 집: 새벽" in line


def test_main_branch_shows_its_opening_lines():
    root = Node("가게", children=[Node("시장", units=["대학가부터 시작한다."], children=[Node("고객"), Node("규모")])])
    assert "[1] 시장 / 대학가부터 시작한다" in keywords.outline(root)


# ---------------- 녹음을 옮긴 글 ----------------
@pytest.mark.parametrize("raw,mended", [
    ("그럼 시작하 도록 하 겠습니다.", "그럼 시작하도록 하겠습니다."),
    ("반죽을 넣습니다 그래서 굽는 시간. 이 길어집니다", "반죽을 넣습니다. 그래서 굽는 시간 이 길어집니다"),
    ("온도를를 재고요 그다음에 식힙니다", "온도를 재고요. 그다음에 식힙니다"),
    ("반죽이라고 합니다라고 말했습니다만 달랐습니다.", "반죽이라고 합니다라고 말했습니다만 달랐습니다."),
    ("제 어머니다 보니 무한한 믿음이 있고 결합합니다.", "제 어머니다 보니 무한한 믿음이 있고 결합합니다."),
])
def test_mend_spoken(raw, mended):
    assert spoken.mend(raw) == mended


@pytest.mark.parametrize("line,empty", [
    ("그럼 살펴보도록 하겠습니다.", True), ("네, 안녕하세요 여러분.", True), ("다음 장으로 넘어가겠습니다.", True), ("들어 주셔서 감사합니다.", True),
    ("효모가 당을 먹습니다.", False), ("발효 온도를 먼저 살펴보겠습니다.", False), ("내년에는 가게를 열겠습니다.", False), ("손님이 감사합니다 하고 나간다.", False),
])
def test_chatter(line, empty):
    assert words.is_chatter(line) is empty


TALK = """그럼 시작하도록 하겠습니다.
오늘은 천연 발효 빵을 굽는 방법에 대해서 한번 알아보도록 하겠습니다. 천연 발효는 공기 속 효모를 키워서 쓰는 것입니다 그래서 시판 효모보다 시간이 오래 걸립니다 대신 신맛과 향이 깊어집니다.
먼저 발효종은 밀가루와 물을 같은 양으로 섞어서 만듭니다 하루에 한 번 새 밀가루를 넣어 줍니다 닷새쯤 지나면 거품이 올라옵니다.
그다음에 굽는 온도는 이백오십 도가 알맞습니다 처음 십오 분은 뚜껑을 덮어 김을 가둡니다 그래야 껍질이 바삭해집니다.
들어 주셔서 감사합니다."""


def test_spoken_text_has_subject_and_no_chatter():
    root = build_map(TALK, None, embed)
    said = " ".join(keywords._everything(root))
    assert root.guessed and "천연 발효 빵" in root.title
    assert "시작하도록" not in said and "감사합니다" not in said
    assert len(keywords.branches(root)) >= 6  # 부호 없이 이어진 말도 문장마다 끊는다


def test_ai_names_the_subject_only_when_guessed():
    data = {"topic": "천연 발효 빵 굽기", "branches": [{"id": "1", "keyword": "공기 속 효모", "important": True}]}
    root = build_map(TALK, None, embed)
    keywords.apply(root, data)
    assert root.title == "천연 발효 빵 굽기"
    root = build_map("# 빵 이야기\n\n" + TALK, None, embed)
    keywords.apply(root, data)
    assert root.title == "빵 이야기"


def test_misheard_words_can_be_fixed_only_in_spoken_text():
    def named(is_spoken):
        root = Node("빵", children=[Node("바겟뜨는 길쭉하게 빗는다"), Node("시간은 이십 분이다")])
        keywords.apply(root, {"branches": [{"id": "1", "keyword": "길쭉한 바게트", "important": True}]}, spoken=is_spoken)
        return root.children[0].title

    assert named(True) == "길쭉한 바게트" and named(False) != "길쭉한 바게트"


# ---------------- 기록하기와 잇기 ----------------
def test_map_goes_to_records_once(client, auth):
    m = client.post("/api/mindmaps/from-text", json={"text": ESSAY}, headers=auth).json()
    url = f"/api/mindmaps/{m['id']}"
    idea = client.post(f"{url}/record", headers=auth).json()
    assert idea["raw_text"] == m["title"] and idea["map_id"] == m["id"] and idea["map_branches"] == m["node_count"] - 1
    assert idea["growing_since"] is None
    assert client.post(f"{url}/record", headers=auth).json()["id"] == idea["id"]
    listed = client.get("/api/ideas", headers=auth).json()
    assert [i["map_id"] for i in listed if i["id"] == idea["id"]] == [m["id"]]

    def name():
        return client.get(f"/api/ideas/{idea['id']}", headers=auth).json()["raw_text"]

    root = m["nodes"][0]["id"]
    client.patch(f"/api/mindmap-nodes/{root}", json={"text": "새 이름"}, headers=auth)
    assert name() == "새 이름"  # 중심 주제를 고치면 기록도 따라간다
    client.post(f"{url}/undo", headers=auth)
    assert name() == m["title"]

    client.delete(f"/api/ideas/{idea['id']}", headers=auth)  # 기록에서 빼도 맵은 남는다
    assert client.get(url, headers=auth).status_code == 200
    again = client.post(f"{url}/record", headers=auth).json()

    # 맵 전체로 두 번째 다이아에 바로 간다
    keep = [n["id"] for n in m["nodes"][1:]]
    r = client.post(f"{url}/start", json={"node_id": root, "keep_ids": keep, "to": "develop", "hmw_text": "어떻게 하면 될까?"}, headers=auth).json()
    assert r["idea"]["id"] == again["id"] and r["definition_id"] and r["idea"]["card_count"] == len(keep) + 1


def test_branch_topic_is_not_the_whole_map(client, auth):
    m = client.post("/api/mindmaps/from-text", json={"text": ESSAY}, headers=auth).json()
    r = client.post(f"/api/mindmaps/{m['id']}/start", json={"node_id": m["nodes"][1]["id"]}, headers=auth).json()
    assert r["idea"]["map_id"] is None
    assert client.post("/api/mindmaps/999999/record", headers=auth).status_code == 404


def test_carried_ideas_can_go_back_to_the_map(client, auth):
    m = client.post("/api/mindmaps/from-text", json={"text": ESSAY}, headers=auth).json()
    root, *rest = [n["id"] for n in m["nodes"]]
    idea = client.post(f"/api/mindmaps/{m['id']}/start", json={"node_id": root, "keep_ids": rest}, headers=auth).json()["idea"]
    url = f"/api/ideas/{idea['id']}"
    cards = {n["id"]: n["card_id"] for n in client.get(f"{url}/map", headers=auth).json()["map"]["nodes"]}
    # 직접 묶은 카드와 고친 카드는 잃지 않게 되돌리지 않는다
    group = client.post(f"{url}/clusters", json={"name": "묶음"}, headers=auth).json()
    client.post(f"/api/clusters/{group['id']}/members", json={"card_id": cards[rest[0]]}, headers=auth)
    client.patch(f"/api/cards/{cards[rest[1]]}", json={"text": "고친 글"}, headers=auth)
    assert set(client.get(f"{url}/map", headers=auth).json()["locked"]) == set(rest[:2])
    for bad in (rest[0], rest[1], root, 999999):
        assert client.post(f"{url}/map/return", json={"node_ids": [bad]}, headers=auth).status_code == 400

    out = client.post(f"{url}/map/return", json={"node_ids": rest[2:]}, headers=auth).json()
    assert len(out["map"]["nodes"]) == len(m["nodes"])  # 생각은 맵에 그대로
    assert len(client.get(f"{url}/cards", headers=auth).json()) == 3  # 주제 + 되돌리지 않은 둘
    client.post(f"/api/mindmaps/{m['id']}/start", json={"node_id": root, "keep_ids": [rest[2]]}, headers=auth)  # 다시 가져오기
    assert len(client.get(f"{url}/cards", headers=auth).json()) == 4


def test_ideas_in_a_skipped_group_can_go_back(client, auth):
    m = client.post("/api/mindmaps/from-text", json={"text": ESSAY}, headers=auth).json()
    root, *rest = [n["id"] for n in m["nodes"]]
    body = {"node_id": root, "keep_ids": rest, "to": "develop", "hmw_text": "어떻게 하면 될까?"}
    idea = client.post(f"/api/mindmaps/{m['id']}/start", json=body, headers=auth).json()["idea"]
    url = f"/api/ideas/{idea['id']}"
    assert client.post(f"{url}/map/return", json={"node_ids": rest}, headers=auth).status_code == 200
    assert len(client.get(f"{url}/clusters", headers=auth).json()[0]["card_ids"]) == 1  # 주제 카드는 남는다
    assert client.get(f"/api/definitions?idea_id={idea['id']}", headers=auth).json()

    plain = client.post("/api/ideas", json={"raw_text": "맵 없는 기록"}, headers=auth).json()
    assert client.get(f"/api/ideas/{plain['id']}/map", headers=auth).json() is None


# ---------------- 풀 문제 문장 후보 ----------------
def test_problem_sentences_come_from_chosen_ideas(client, auth, monkeypatch):
    m = make(client, auth, "골목 빵집")
    root = m["nodes"][0]["id"]
    dawn = add(client, auth, m, root, "새벽 손님은 문 연 가게를 못 찾는다, 문의 010-1234-5678")
    add(client, auth, m, root, "반죽 온도가 날마다 다르다")
    sent = []
    llm = client.app.state.app_state.llm
    real = llm.generate

    async def spy(prompt, *a):
        sent.append(prompt.user)
        return await real(prompt, *a)

    monkeypatch.setattr(llm, "generate", spy)
    r = client.post(f"/api/mindmaps/{m['id']}/problems", json={"node_id": root, "keep_ids": [dawn]}, headers=auth).json()
    assert len(r["problems"]) == 1 and "새벽 손님" in r["problems"][0]["hmw"] and "새벽 손님" in r["about"] and not r["needs_ok"]
    assert "1234" not in sent[0]
    assert client.post(f"/api/mindmaps/{m['id']}/problems", json={"node_id": 999999}, headers=auth).status_code == 400


def test_map_made_without_ai_is_not_sent_until_allowed(client, auth, monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("보내면 안 된다")

    plain, named = from_text(client, auth), from_text(client, auth, use_ai=True)

    def ask(m, **body):
        return client.post(f"/api/mindmaps/{m['id']}/problems", json={"node_id": m["nodes"][0]["id"], **body}, headers=auth).json()

    assert ask(named)["problems"] and ask(plain, use_ai=True)["problems"]
    monkeypatch.setattr(client.app.state.app_state.llm, "generate", boom)
    assert ask(plain) == {"about": None, "problems": [], "needs_ok": True}


def test_problem_sentences_fall_back_to_nothing(client, auth, monkeypatch):
    async def fail(*a, **k):
        raise AllProvidersFailed(["429"])

    m = make(client, auth, "골목 빵집")
    monkeypatch.setattr(client.app.state.app_state.llm, "generate", fail)
    r = client.post(f"/api/mindmaps/{m['id']}/problems", json={"node_id": m["nodes"][0]["id"]}, headers=auth)
    assert r.json() == {"about": None, "problems": [], "needs_ok": False}


@pytest.mark.parametrize("hmw,ok", [
    ("어떻게 하면 새벽 손님이 문 연 가게를 찾아 헤매지 않을 수 있을까?", True),
    ("어떻게 하면 골목 빵집 계획서 문제를 덜 수 있을까?", False),  # 제목만 끼움
    ("어떻게 하면 우주 비행사가 잠을 잘 잘 수 있을까?", False),  # 맵에 없는 이야기
    ("어떻게 하면 새벽 손님 300명이 가게를 찾을 수 있을까?", False),  # 없는 숫자
    ("새벽 손님이 가게를 못 찾는다", False),
])
def test_only_grounded_problem_sentences_are_shown(hmw, ok):
    source = problems.outline([("새벽 손님", "문 연 가게를 못 찾아 헤맨다")])
    assert bool(problems.pick({"problems": [{"hmw": hmw, "who": "새벽 손님"}]}, "골목 빵집 계획서", source)) is ok


@pytest.mark.parametrize("text,ok", [
    ("새벽 손님이 문 연 가게를 못 찾아 헤맨다는 이야기예요.", True),
    ("시장 잠재력이 매우 크고 투자 가치가 뛰어난 훌륭한 아이템이에요.", False),  # 맵에 없는 평가
    ("새벽 손님 300명이 문 연 가게를 못 찾아 헤맨다는 이야기예요.", False),  # 없는 숫자
    ("", False),
])
def test_topic_is_explained_in_words_from_the_map(text, ok):
    source = problems.outline([("새벽 손님", "문 연 가게를 못 찾아 헤맨다")])
    assert bool(problems.about({"about": text}, source)) is ok


# ---------------- 세 층, 문장 가지 ----------------
def test_old_fourth_level_is_shown_as_details(client, auth):
    m = from_text(client, auth)
    root = m["nodes"][0]["id"]
    third = next(n for n in m["nodes"] if n["parent_id"] not in (None, root))
    db = next(get_db())
    try:
        old = [MindmapNode(mindmap_id=m["id"], parent_id=third["id"], position=i, text=f"옛 넷째 {i}", note=f"옛 원문 {i}", source="file") for i in (1, 2)]
        db.add_all(old)
        db.flush()
        db.add(MindmapNode(mindmap_id=m["id"], parent_id=old[0].id, position=1, text="다섯째", source="file"))
        db.commit()
        kept = old[1].id
    finally:
        db.close()
    seen = client.get(f"/api/mindmaps/{m['id']}", headers=auth).json()
    assert seen["node_count"] == m["node_count"] == client.get("/api/mindmaps", headers=auth).json()[0]["node_count"]
    note = next(n["note"] for n in seen["nodes"] if n["id"] == third["id"])
    assert all(t in note for t in ("- 옛 넷째 1", "옛 원문 2", "다섯째"))
    # 직접 고치거나 더한 가지는 네 번째 층이어도 맵에 보인다
    seen = client.patch(f"/api/mindmap-nodes/{kept}", json={"text": "내가 고친 말"}, headers=auth).json()
    assert "내가 고친 말" in [n["text"] for n in seen["nodes"]] and "옛 넷째 1" not in [n["text"] for n in seen["nodes"]]
    mine = client.post(f"/api/mindmaps/{m['id']}/nodes", json={"parent_id": third["id"], "text": "내 생각"}, headers=auth).json()
    assert "내 생각" in [n["text"] for n in mine["nodes"]]


def test_sentence_names_get_a_second_try():
    said = "저녁이면 구운 빵이 그대로 남아 버려진다"
    root = Node("빵집", children=[Node("남는 빵", children=[Node(said), Node("새벽 손님")]), Node("줄을 오래 선다")])
    assert keywords.wordy(root) == {"1-1", "2"} and keywords.wordy(root, themed=True) == {"1-1"}
    assert "새벽 손님" not in keywords.outline(root, {"1-1"})
    data = {"branches": [{"id": "1-1", "keyword": "저녁마다 버리는 빵"}, {"id": "1-2", "keyword": "빵"}, {"id": "2", "keyword": "우주 비행사"}]}
    assert keywords.shorten(root, data, {"1-1", "2"}) == 1
    first = root.children[0].children[0]
    assert first.title == "저녁마다 버리는 빵" and first.units == [said]  # 원래 문장은 남긴다
    assert root.children[0].children[1].title == "새벽 손님" and root.children[1].title == "줄을 오래 선다"


def test_second_try_runs_only_with_ai_and_may_fail(client, auth, monkeypatch):
    llm = client.app.state.app_state.llm
    real, sent = llm.generate, []

    async def lazy(prompt, *a):
        """첫 번째에는 한 가지만 이름을 짓고, 두 번째는 실패한다."""
        sent.append(prompt.prompt_id)
        if prompt.prompt_id == "map_shorten":
            raise AllProvidersFailed(["429"])
        res = await real(prompt, *a)
        res.data["branches"] = res.data["branches"][:1]
        return res

    monkeypatch.setattr(llm, "generate", lazy)
    from_text(client, auth)
    assert not sent
    m = from_text(client, auth, use_ai=True)
    assert sent == ["map_keywords", "map_shorten"] and m["notice"] is None and m["node_count"] > 3


# ---------------- 세부 내용 ----------------
def patch_node(client, auth, nid, **body):
    r = client.patch(f"/api/mindmap-nodes/{nid}", json=body, headers=auth)
    assert r.status_code == 200, r.text
    m = r.json()
    return m, next(n for n in m["nodes"] if n["id"] == nid)


def test_details_come_from_the_note_without_ai():
    note = "남는 빵 이야기\n저녁이면 구운 빵이 남는다. 그대로 버리는 날이 많다.\n- 식빵\n  식빵이 가장 많이 남는다.\n- 단팥빵"
    core, points = details.from_note("버리는 빵", note)
    assert core == "저녁이면 구운 빵이 남는다." and points == ["식빵", "단팥빵"]
    assert details.quote(note, core, points) is None  # 핵심이 원문 그대로면 되풀이하지 않는다
    assert details.quote(note, "식빵을 가장 많이 남긴다", []) == "식빵이 가장 많이 남는다."
    assert details.from_note("새벽 손님", None) == (None, [])


def test_ai_details_must_come_from_the_note():
    node = ("버리는 빵", "저녁이면 구운 빵이 남는다. 그대로 버리는 날이 많다.")
    good = {"id": "1", "core": "저녁에 남은 빵을 그대로 버린다.", "points": ["저녁마다 남는 빵", "우주 비행사 식단", "빵 300개 버림"]}
    assert details.tidy({"branches": [good]}, [node]) == [("저녁에 남은 빵을 그대로 버린다.", ["저녁마다 남는 빵"])]
    core, points = details.tidy({"branches": [{"id": "1", "core": "시장 잠재력이 매우 크다", "points": None}]}, [node])[0]
    assert core == "저녁이면 구운 빵이 남는다." and points  # 못 쓸 답이면 원문에서 고른다


def test_details_are_made_once_and_only_when_allowed(client, auth, monkeypatch):
    plain, named = from_text(client, auth), from_text(client, auth, use_ai=True)
    assert not plain["details_todo"] and named["details_todo"]
    sent = []
    llm = client.app.state.app_state.llm
    real = llm.generate

    async def spy(prompt, *a):
        sent.append(prompt.prompt_id)
        return await real(prompt, *a)

    monkeypatch.setattr(llm, "generate", spy)
    client.post(f"/api/mindmaps/{plain['id']}/details", headers=auth)
    assert not sent
    for _ in range(2):
        m = client.post(f"/api/mindmaps/{named['id']}/details", headers=auth).json()
        assert not m["details_todo"]
    assert sent == ["map_details"] and any(n["detail"] and n["detail"]["core"] for n in m["nodes"])


def test_details_stay_when_ai_fails(client, auth, monkeypatch):
    m = from_text(client, auth, use_ai=True)

    async def fail(*a, **k):
        raise AllProvidersFailed(["429"])

    monkeypatch.setattr(client.app.state.app_state.llm, "generate", fail)
    after = client.post(f"/api/mindmaps/{m['id']}/details", headers=auth).json()
    assert after["details_todo"] and [n["detail"] for n in after["nodes"]] == [n["detail"] for n in m["nodes"]]


def test_add_and_drop_details(client, auth):
    m = from_text(client, auth, use_ai=True)
    n = next(n for n in m["nodes"] if n["note"] and n["parent_id"])
    m, after = patch_node(client, auth, n["id"], add_point="  내가 더한   생각 ")
    assert after["detail"]["points"][-1] == {"text": "내가 더한 생각", "mine": True} and m["undo"] == "detail"
    m = client.post(f"/api/mindmaps/{m['id']}/details", headers=auth).json()  # AI가 정리해도 직접 더한 것은 남는다
    seen = next(x for x in m["nodes"] if x["id"] == n["id"])["detail"]["points"]
    assert seen[-1]["mine"] and len(seen) > 1
    _, after = patch_node(client, auth, n["id"], drop_point=seen[0]["text"])
    assert after["detail"]["points"] == seen[1:]
    m = undo(client, auth, m)
    assert next(x for x in m["nodes"] if x["id"] == n["id"])["detail"]["points"] == seen


def test_plain_branch_can_have_details(client, auth):
    m = make(client, auth, "골목 빵집")
    nid = add(client, auth, m, m["nodes"][0]["id"], "새벽 손님")
    _, n = patch_node(client, auth, nid, add_point="첫차 시간에 맞추기")
    assert n["detail"] == {"core": None, "points": [{"text": "첫차 시간에 맞추기", "mine": True}], "quote": None}
