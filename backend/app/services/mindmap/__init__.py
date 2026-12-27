"""텍스트 파일(주로 다른 AI와 나눈 대화) → 3단계 마인드맵. 여기까지는 서버 안에서만 돈다.

words.py  이어 쓴 글을 문장으로 끊고, 긴 문장을 짧은 가지 제목으로 줄인다 (형태소 분석)
parse.py  글을 읽어 제목·목록·말한 사람을 살린 나무로 만든다 (규칙)
embed.py  작은 로컬 임베딩 모델 (ONNX, CPU)
build.py  나무를 '중심 주제 / 큰 가지 / 작은 가지'에 맞춘다. 층이 부족하거나 가지가 너무 많을 때만 임베딩으로 묶는다
keywords.py  (사용자가 고르면) 묶인 가지마다 범용 AI가 핵심 키워드를 붙인다. 부르는 일은 api/mindmaps.py가 한다
details.py  가지를 눌렀을 때 보여 줄 핵심 내용·세부 아이디어·원문 한 마디
problems.py  바로 해결책으로 갈 때, 고른 가지에서 풀 문제 문장 후보를 고른다 (범용 AI)
"""
from app.services.mindmap.build import build_map, near_mains
from app.services.mindmap.parse import Node

__all__ = ["Node", "build_map", "near_mains"]
