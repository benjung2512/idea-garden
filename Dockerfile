# 운영용 이미지: 프론트(빌드 결과)와 백엔드를 한 컨테이너에서 띄운다.
# 서버(Oracle ARM VM)에서 직접 빌드하므로 x86·ARM 모두 동작해야 한다.

# ---- 1) 프론트 빌드 ----
FROM node:22-slim AS web
WORKDIR /repo/frontend
# 체험판 코드가 ../data 의 목업 사례를 가져오므로 저장소 구조를 그대로 둔다
COPY data/ /repo/data/
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2) 백엔드 ----
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 HF_HOME=/opt/hf
WORKDIR /srv/backend

# CPU 전용 torch (CUDA 판은 수 GB라 쓰지 않는다)
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY backend/requirements.txt backend/requirements-ml.txt ./
RUN pip install -r requirements.txt -r requirements-ml.txt
# 임베딩 모델을 이미지에 미리 받아 둔다 (서버 시작마다 받지 않게)
RUN python -c "from sentence_transformers import SentenceTransformer as S; S('intfloat/multilingual-e5-small', device='cpu')"

# 마인드맵 자동 생성용 작은 모델도 이미지에 미리 받아 둔다
COPY backend/scripts/fetch_mindmap_model.py /tmp/fetch_mindmap_model.py
RUN python /tmp/fetch_mindmap_model.py /opt/mindmap-model
ENV MINDMAP_MODEL_DIR=/opt/mindmap-model

# 음성·손글씨를 글로 바꾸는 모델 (약 260MB)
COPY backend/requirements-ocr.txt backend/requirements-stt.txt ./
RUN pip install -r requirements-ocr.txt -r requirements-stt.txt
COPY backend/scripts/fetch_extract_models.py /tmp/fetch_extract_models.py
RUN python /tmp/fetch_extract_models.py /opt/extract-models handwriting speech
ENV EXTRACT_MODEL_DIR=/opt/extract-models

COPY data/ /srv/data/
COPY backend/ ./
COPY --from=web /repo/frontend/dist ./static
ENV STATIC_DIR=/srv/backend/static

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
