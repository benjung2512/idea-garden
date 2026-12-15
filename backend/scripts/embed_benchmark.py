"""0단계: multilingual-e5-small을 CPU에서 로드해 한국어 문장 임베딩 속도를 잰다.

실행 (backend/ 에서): python -m scripts.embed_benchmark
"""
import time

from app.ml.embedder import E5Embedder, cosine

SENTENCES = [
    "버스가 언제 올지 몰라 추운 데서 오래 기다린다",
    "버스 정류장에 앉을 곳이 없다",
    "과제 마감일을 자꾸 잊어버린다",
    "팀플에서 누가 뭘 하는지 모르겠다",
    "지하철 환승할 때 몇 번 출구인지 헷갈린다",
] * 4

t0 = time.perf_counter()
emb = E5Embedder()
print(f"모델 로드: {time.perf_counter() - t0:.1f}s")

emb.embed(["워밍업"])
t0 = time.perf_counter()
for s in SENTENCES:
    emb.embed([s])
one = (time.perf_counter() - t0) / len(SENTENCES)
print(f"문장 하나씩: 평균 {one * 1000:.0f}ms")

t0 = time.perf_counter()
vecs = emb.embed(SENTENCES)
print(f"{len(SENTENCES)}문장 한 번에: {(time.perf_counter() - t0) * 1000:.0f}ms")
print("유사도 예시 (버스 대기 vs 정류장 의자):", round(cosine(vecs[0], vecs[1]), 3))
print("유사도 예시 (버스 대기 vs 과제 마감):", round(cosine(vecs[0], vecs[2]), 3))
