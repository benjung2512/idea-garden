"""테스트 공용: 기록 하나를 골라 키우기 시작하고 Discover 카드를 발산한다."""


def grow(client, auth, texts: list[str]) -> tuple[int, list[int]]:
    """texts[0]을 메인 기록으로 쓰고 키우기 시작 → 첫 카드가 된다. 나머지는 Discover에서 더 적은 카드.

    (주제 id, 카드 id 목록[texts 순서]) 를 돌려준다.
    """
    idea = client.post("/api/ideas", json={"raw_text": texts[0]}, headers=auth).json()
    client.post(f"/api/ideas/{idea['id']}/grow", headers=auth)
    first = client.get(f"/api/ideas/{idea['id']}/cards", headers=auth).json()[0]["id"]
    rest = [
        client.post(f"/api/ideas/{idea['id']}/cards", json={"text": t}, headers=auth).json()["id"]
        for t in texts[1:]
    ]
    return idea["id"], [first, *rest]


def cluster(client, auth, idea_id: int, name: str, card_ids: list[int], statement: str | None = None) -> int:
    c = client.post(f"/api/ideas/{idea_id}/clusters", json={"name": name}, headers=auth).json()
    for i in card_ids:
        client.post(f"/api/clusters/{c['id']}/members", json={"card_id": i}, headers=auth)
    if statement:
        client.patch(f"/api/clusters/{c['id']}", json={"statement": statement}, headers=auth)
    return c["id"]
