"""5Whys 답 살피기: 막힌 답 → 멈출지·다른 쪽에서 볼지, 본성·사회 구조 답 → 윗단계를 원인 후보로."""
import pytest

from app.core.config import Settings
from app.ml.embedder import FakeEmbedder
from app.services.whys_signal import char_overlap, detect, threshold
from tests.helpers import cluster, grow


@pytest.fixture
def s():
    return Settings(embedder="fake", _env_file=None)


def sig(s, answer, prev=(), statement=None):
    return detect(answer, list(prev), FakeEmbedder(), s, statement=statement)


@pytest.mark.parametrize("answer", ["모르겠어요", "음 잘 모르겠다", "글쎄요", "그냥", "딱히", "...", "ㅎㅎ", "생각이 안 나요"])
def test_unknown(s, answer):
    out = sig(s, answer, ["수업에 늦을까 봐"])
    assert out and (out.kind, out.reason) == ("stuck", "unknown")


def test_short(s):
    out = sig(s, "비싸서", ["와인을 잘 몰라서"])
    assert out and out.reason == "short"
    assert sig(s, "와인 가격이 비싸서", ["와인을 잘 몰라서"]) is None


def test_repeat_previous_answer_or_statement(s):
    out = sig(s, "버스가 언제 올지 몰라서요", ["수업에 늦을까 봐", "버스가 언제 올지 몰라서"])
    assert out and out.reason == "repeat" and out.similar_to == "버스가 언제 올지 몰라서"
    out = sig(s, "버스 기다리는 시간이 춥고 불안해", [], statement="버스를 기다리는 시간이 춥고 불안하다")
    assert out and out.reason == "repeat"


@pytest.mark.parametrize(
    "answer,reason",
    [
        ("사람은 원래 귀찮아해", "nature"),
        ("인간은 원래 이기적이니까", "nature"),
        ("사람은 편한 걸 찾는 동물이야", "nature"),
        ("다들 원래 그렇게 살아", "nature"),
        ("사람은 변화를 싫어하니까", "nature"),
        ("자본주의 사회라서", "society"),
        ("사회 구조가 그렇게 되어 있어서", "society"),
        ("세상이 원래 불공평하니까", "society"),
        ("어쩔 수 없는 일이야", "society"),
    ],
)
def test_bedrock_shows_answer_above_as_candidate(s, answer, reason):
    out = sig(s, answer, ["수업에 늦을까 봐", "버스 도착 정보가 늦게 올라와서"])
    assert out and out.kind == "bedrock" and out.reason == reason
    assert out.candidate == "버스 도착 정보가 늦게 올라와서"


def test_bedrock_on_first_answer_has_no_candidate(s):
    out = sig(s, "사람은 원래 귀찮아해", [], statement="메모를 자꾸 안 하게 된다")
    assert out and out.kind == "bedrock" and out.candidate is None


@pytest.mark.parametrize(
    "answer",
    [
        "잘 모르는 사람에게 물어보기가 부담스러워서",
        "버스가 하나뿐이라 어쩔 수 없이 오래 기다려서",
        "반려동물이 아파서 병원에 자주 가야 해서",
        "원래 다니던 학원이 멀어져서",
        "앱에 정보가 늦게 올라와서",
    ],
)
def test_ordinary_answers_pass(s, answer):
    assert sig(s, answer, ["수업에 늦을까 봐"]) is None


def test_thresholds_per_embedder():
    e5 = Settings(embedder="e5", _env_file=None)
    gm = Settings(embedder="gemini", _env_file=None, whys_repeat_sim_gemini=0.8)
    assert threshold(e5, "repeat") == e5.whys_repeat_sim_e5
    assert threshold(gm, "repeat") == 0.8
    assert threshold(gm, "bedrock") == gm.whys_bedrock_sim_gemini


def test_char_overlap():
    assert char_overlap("버스가 언제 올지 몰라서", "버스가 언제 올지 몰라서요!") == 1.0
    assert char_overlap("버스가 언제 올지 몰라서", "앱에 정보가 늦게 올라와서") < 0.3


def test_check_endpoint_and_other_angle(client, auth):
    idea_id, ids = grow(client, auth, ["통학이 힘들다", "버스가 언제 올지 몰라 추운 데서 기다린다"])
    c = cluster(client, auth, idea_id, "대중교통 대기", ids, "버스를 기다리는 시간이 춥고 불안하다")
    q = client.post(f"/api/clusters/{c}/fivewhys/next", headers=auth).json()["question"]
    client.post(f"/api/questions/{q['id']}/answer", json={"answer_text": "수업에 늦을까 봐"}, headers=auth)
    q2 = client.post(f"/api/clusters/{c}/fivewhys/next", headers=auth).json()["question"]

    check = lambda t: client.post(  # noqa: E731
        f"/api/clusters/{c}/fivewhys/check", json={"answer_text": t}, headers=auth
    ).json()["signal"]
    assert check("모르겠어요")["reason"] == "unknown"
    assert check("수업에 늦을까 봐서")["reason"] == "repeat"
    b = check("사람은 원래 귀찮아해")
    assert b["kind"] == "bedrock" and b["candidate"] == "수업에 늦을까 봐"
    assert check("버스 도착 정보가 늦게 올라와서") is None

    # 다른 쪽에서 보기: 답하지 않은 질문은 건너뛰고, 같은 깊이에서 새 질문
    st = client.post(f"/api/clusters/{c}/fivewhys/next?angle=other", headers=auth).json()
    assert st["depth"] == 1 and st["question"]["id"] != q2["id"]
    skipped = [h for h in st["history"] if h["id"] == q2["id"]][0]
    assert skipped["feedback"] == "skip" and skipped["answer_text"] is None
    # 다시 부르면 같은 새 질문 (건너뛴 질문으로 돌아가지 않음)
    again = client.post(f"/api/clusters/{c}/fivewhys/next", headers=auth).json()
    assert again["question"]["id"] == st["question"]["id"]
