"""생각 메모: 어느 단계에서든 주제에 남기고, 정의에서 다른 카드와 함께 묶는다."""
import pytest


@pytest.fixture
def idea(client, auth):
    i = client.post("/api/ideas", json={"raw_text": "한 번 입은 옷을 둘 곳이 애매하다"}, headers=auth).json()
    client.post(f"/api/ideas/{i['id']}/grow", headers=auth)
    return i


@pytest.mark.parametrize("stage", ["discover", "define", "develop", "deliver"])
def test_memo_in_any_stage_joins_cards(client, auth, idea, stage):
    r = client.post(f"/api/ideas/{idea['id']}/memos", json={"text": " 몇 번 입었는지 적어 두면 좋겠다 ", "stage": stage}, headers=auth)
    assert r.status_code == 200
    memo = r.json()
    assert (memo["text"], memo["source"], memo["stage"]) == ("몇 번 입었는지 적어 두면 좋겠다", "memo", stage)
    cards = client.get(f"/api/ideas/{idea['id']}/cards", headers=auth).json()
    assert [c["source"] for c in cards] == ["memo", "user"]


def test_memo_keeps_its_stage_when_clustered(client, auth, idea):
    memo = client.post(f"/api/ideas/{idea['id']}/memos", json={"text": "세탁 시점도 헷갈린다", "stage": "develop"}, headers=auth).json()
    c = client.post(f"/api/ideas/{idea['id']}/clusters", json={"name": "옷 관리"}, headers=auth).json()
    c = client.post(f"/api/clusters/{c['id']}/members", json={"card_id": memo["id"]}, headers=auth).json()
    assert c["card_ids"] == [memo["id"]]
    cards = client.get(f"/api/ideas/{idea['id']}/cards", headers=auth).json()
    assert next(x for x in cards if x["id"] == memo["id"])["stage"] == "develop"


def test_memo_rejects_blank_unknown_stage_and_not_growing(client, auth, idea):
    url = f"/api/ideas/{idea['id']}/memos"
    assert client.post(url, json={"text": "   ", "stage": "define"}, headers=auth).status_code == 422
    assert client.post(url, json={"text": "생각", "stage": "main"}, headers=auth).status_code == 422
    other = client.post("/api/ideas", json={"raw_text": "아직 안 키움"}, headers=auth).json()
    assert client.post(f"/api/ideas/{other['id']}/memos", json={"text": "생각", "stage": "define"}, headers=auth).status_code == 400
