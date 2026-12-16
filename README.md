# 🌱 아이디어 정원 (Idea Garden)

일상에서 떠올린 불편함과 아이디어가 사라지지 않도록, **AI가 사용자에게 질문하며** 더블 다이아몬드
(Discover → Define → Develop → Deliver) 과정을 함께 걷는 앱입니다.

지금 저장소는 **첫 세로 사이클**까지 동작합니다.

> 폰에서 아이디어 여러 개를 적고 → 묶음을 하나 만들고 → 5Whys 질문을 5번 받아 답하면 → 모든 기록이 DB에 남는다.

설계와 계획:
- [더블 다이아몬드 가이딩 하이브리드 AI 설계](https://claude.ai/artifact/P2vsKon5k65hxQGxLoCjPS)
- [하이브리드 AI 구현 계획서](https://claude.ai/artifact/NTbbR1F1SsXjbzmZdNq8aF)

---

## 빠른 시작 (API 키 없이 로컬에서 돌려 보기)

필요한 것: Python 3.12+, Node 22+, Docker (PostgreSQL용)

```bash
# 1) DB (PostgreSQL 16 + pgvector)
docker compose up -d db

# 2) 백엔드
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                   # 기본값: LLM_MODE=fake, EMBEDDER=fake
alembic upgrade head                                   # 테이블 생성
uvicorn app.main:app --reload --port 8000              # http://localhost:8000/docs 에서 API 확인

# 3) 프론트 (새 터미널)
cd frontend
npm install
npm run dev                                            # http://localhost:5173
```

초대 코드는 `.env`의 `INVITE_CODES` (기본 `BETA2027`), 닉네임은 아무거나 넣으면 됩니다.
폰에서 보려면 `npm run dev -- --host` 후 같은 와이파이에서 `http://<내 PC IP>:5173` 으로 접속하세요.

`LLM_MODE=fake`면 AI 호출 없이 고정 질문으로 흐름만 돌고, `EMBEDDER=fake`면 무거운 모델 없이 대충 비슷한
벡터를 씁니다. 실제 AI와 임베딩은 아래처럼 켭니다.

### 실제 AI 켜기

1. [Google AI Studio](https://aistudio.google.com/)에서 Gemini API 키 발급 → `.env`의 `GEMINI_API_KEY`
2. (폴백용) OpenAI API 키 발급, 크레딧 충전, **콘솔에서 프로젝트 월 예산 한도 설정** → `OPENAI_API_KEY`
3. `.env`에서 `LLM_MODE=live`
4. `OPENAI_MONTHLY_BUDGET_USD`를 콘솔 예산과 같은 값으로 (금액 미정, 예시 20)

### 실제 임베딩(multilingual-e5-small) 켜기

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu   # CPU 전용 torch
pip install -r requirements-ml.txt
python -m scripts.embed_benchmark     # 0단계: CPU에서 문장 하나당 속도 측정
```
그다음 `.env`에서 `EMBEDDER=e5`. 서버 시작 시 모델을 한 번만 로드합니다(첫 실행 때 Hugging Face에서 내려받음).

### 테스트

```bash
cd backend && pytest -q                        # sqlite로 빠르게
TEST_DATABASE_URL=postgresql+psycopg://idea:idea@localhost:5432/idea_test pytest -q   # 실제 PostgreSQL로
cd frontend && npm run build                   # 타입 검사 + 빌드
```
PR을 올리면 GitHub Actions가 둘 다 자동으로 돌립니다 (`.github/workflows/ci.yml`).

---

## 구조

```
idea-garden/
├─ backend/                 Python FastAPI
│  ├─ app/
│  │  ├─ main.py            앱 진입점, 라우터 등록, 시작 시 모델 로드
│  │  ├─ models.py          DB 테이블 (users, ideas, problem_cards, clusters, cluster_members, question_logs)
│  │  ├─ schemas.py         API 입출력 형식
│  │  ├─ deps.py            전역 객체 조립 (임베딩, 라우터, 프롬프트, LLM 클라이언트)
│  │  ├─ router.py          라우팅 표(config/routing.yaml) 읽기 → question_type별 등급
│  │  ├─ prompts.py         prompts/ 파일 읽기·조립
│  │  ├─ api/               HTTP 엔드포인트 (auth, discover, define, questions)
│  │  ├─ services/questions.py  질문 파이프라인: 라우팅→프롬프트→LLM→검증→로그 저장
│  │  ├─ llm/               제공사 추상화
│  │  │  ├─ base.py         Provider 인터페이스, 오류 종류
│  │  │  ├─ client.py       LLMClient: 폴백·429 차단 기억·월 비용 상한·강등
│  │  │  ├─ gemini.py       Gemini 어댑터
│  │  │  ├─ openai_provider.py  OpenAI 어댑터
│  │  │  └─ fake.py         키 없이 돌리는 가짜 제공사
│  │  ├─ ml/embedder.py     multilingual-e5-small (CPU) / 가짜 임베더
│  │  └─ core/              설정, DB 연결, 로그인 토큰, 하루 질문 한도
│  ├─ config/
│  │  ├─ models.yaml        등급 → 제공사 순서·모델 이름·가격  ← 모델 바꿀 땐 여기만
│  │  └─ routing.yaml       question_type → 단계·등급·프롬프트  ← 라우팅 바꿀 땐 여기만
│  ├─ prompts/              프롬프트 파일 (코드 몰라도 수정 가능, prompts/README.md)
│  │  └─ eval/              프롬프트 시험용 예시 입력
│  ├─ scripts/              embed_benchmark.py, prompt_eval.py
│  ├─ alembic/              DB 마이그레이션
│  └─ tests/
├─ frontend/                React + Vite PWA (TypeScript)
│  └─ src/
│     ├─ api.ts             백엔드 호출 (VITE_API_BASE, 기본 /api)
│     ├─ types.ts
│     ├─ screens/           Login, Discover(기록하기), Define(묶어 보기)
│     └─ components/        QuestionBubble(질문·답·평가), FiveWhysPanel
├─ data/feed_seed/          정보 피드 사례 CSV (다음 단계)
└─ docker-compose.yml       로컬 PostgreSQL + pgvector
```

## 요청 하나가 처리되는 순서

`POST /api/clusters/{id}/fivewhys/next`를 예로 들면:

1. **요청 수신**: 프론트가 단계·질문 종류·대상 id를 보낸다.
2. **경량 처리**: 묶음 카드가 많으면 임베딩 중심에 가까운 대표 카드 8개만 고른다 (`define.py: representative_cards`).
3. **라우팅**: `routing.yaml`에서 `5whys → cheap`.
4. **프롬프트 조립**: `prompts/common.md` + `prompts/fivewhys.yaml`에 묶음 문장·카드·이전 문답을 끼워 넣는다.
5. **LLM 호출**: `LLMClient.generate(prompt, "cheap", schema)` → `models.yaml` 순서대로 Gemini → (429면) OpenAI.
6. **검증·저장**: JSON인지, 질문이 하나인지, 답을 주지 않는지, 이전 질문 반복이 아닌지 점검 → 실패하면 한 번 더,
   그래도 안 되면 프롬프트 파일의 고정 질문. 결과는 모두 `question_logs`에 남는다
   (보낸 요약, 프롬프트 버전, 제공사·모델, 라우팅 이유, 토큰, 비용, 이후 답·답 길이·걸린 시간·좋아요).

## 폴백 규칙 (`app/llm/client.py`)

| 상황 | 동작 |
|---|---|
| Gemini 429 (분당 한도) | 같은 등급 OpenAI로 바로 넘김, Gemini는 60초 건너뜀 |
| Gemini 429 (일일 한도) | OpenAI로 넘김, Gemini는 태평양 시간 자정(한도 초기화)까지 건너뜀 |
| 5xx·시간 초과 | 한 번 재시도 후 다음 제공사 |
| OpenAI 월 비용 80% | 경고 로그 (TODO: 알림 연결) |
| OpenAI 월 비용 100% | OpenAI 호출 중단 |
| premium 전부 실패 | cheap으로 강등 |
| 전부 실패 | 고정 질문 (사용자 흐름은 멈추지 않음) |

**Gemini 무료 티어 주의**
- 2026-12 기준 무료 티어는 Flash 계열(`gemini-3.8-flash`, `gemini-3.6-flash`, flash-lite)만 있고 Pro는 없습니다.
  그래서 `premium`의 1순위도 당분간 `gemini-3.8-flash`로 두었습니다. 결제를 연결하면 `models.yaml`에서
  `gemini-3.1-pro-preview`로 바꾸세요. 실제 한도는 AI Studio에서 확인합니다.
- 무료 사용분은 Google이 제품 개선에 쓰고 사람이 검토할 수 있습니다. 그래서 범용 AI에는 카드 문장과 요약만 보내고
  이름·연락처는 보내지 않으며, 로그인 화면에서 외부 AI 전송 동의를 필수로 받습니다. 18세 미만 대상 앱에는 쓸 수 없습니다.

## API 요약

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api/auth/login` | 초대 코드 + 닉네임 + 동의 → 토큰 |
| POST | `/api/ideas` | 원문 저장 + 문제 카드 생성(임베딩) |
| GET | `/api/cards` | 내 카드 |
| POST | `/api/cards/{id}/question` | 다음 질문 (해결책형이면 revert, 아니면 concrete) |
| POST | `/api/cards/{id}/revert` | 해결책형 → 불편함 문장으로 (원문은 reverted_from) |
| GET/POST/PATCH/DELETE | `/api/clusters...` | 묶음 만들기·이름·한 문장·삭제 |
| POST/DELETE | `/api/clusters/{id}/members` | 카드 넣기/빼기 (added_by: user/hint) |
| GET | `/api/clusters/{id}/hints` | 가까운 카드 3개 (요청할 때만) |
| GET/POST | `/api/clusters/{id}/fivewhys[/next]` | 5Whys 상태 / 다음 질문 |
| POST | `/api/questions/{id}/answer`, `/feedback` | 답하기, 좋아요/별로/건너뛰기 |

자세한 형식은 서버를 켜고 `http://localhost:8000/docs`.

## 함께 개발하는 방법

- 브랜치: `main`(배포) + 기능 브랜치. 기능 단위로 PR을 올리고 서로 리뷰합니다.
- API 키는 `.env`에만. **절대 커밋하지 않습니다** (`.gitignore`에 있음).
- 모델 이름·가격·등급을 바꿀 때는 `config/*.yaml`만, 질문 문구는 `prompts/`만 고치면 됩니다.
  프롬프트를 고치면 `version`을 올려 주세요 (로그에서 버전별 반응 비교).
- DB 테이블을 바꾸면: `alembic revision --autogenerate -m "설명"` → 생성된 파일 확인 → `alembic upgrade head`.

계획서의 역할 분담 제안:

| 영역 | 담당 | 시작점 |
|---|---|---|
| DB·FastAPI 뼈대, LLM 어댑터·라우터·question_logs, 프롬프트 | yoonsu | `app/llm/`, `app/services/`, `prompts/` |
| 임베딩 서비스, 묶음 힌트, 유사도 검색 | 박성철 | `app/ml/embedder.py`, `api/define.py: hints` |
| 정보 피드 사례 수집·적재 스크립트 | 박성철 | `data/feed_seed/` (다음 단계) |
| Oracle 서버 구축과 배포 | 박성철 (yoonsu 검토) | 아래 '다음 할 일' |
| React PWA 화면 | yoonsu 주도, 박성철 일부 | `frontend/src/screens/` |

## 다음 할 일

**0단계 남은 준비 (사람이 해야 함)**
- [ ] Gemini API 키 발급, AI Studio에서 무료 한도 확인 → `models.yaml` 모델 확정
- [ ] OpenAI 키·크레딧·프로젝트 예산 한도, 월 상한 금액 결정
- [ ] Oracle Cloud Always Free ARM VM 생성, Docker + PostgreSQL/pgvector 설치
- [ ] `scripts/embed_benchmark.py`로 VM에서 임베딩 속도 측정
- [ ] `python -m scripts.prompt_eval concrete` 등으로 프롬프트 시험, `prompts/eval/` 예시 채우기
      (solution_detect 정답 50개, revert 20개)

**4단계: 배포와 내부 시험**
- [ ] 프론트 Cloudflare Pages 배포 (`VITE_API_BASE=https://<백엔드 주소>/api`)
- [ ] 백엔드 Oracle VM + HTTPS, `CORS_ORIGINS`에 프론트 주소
- [ ] 팀원 2명이 각자 아이디어 10개로 한 사이클 시험, 불편한 점과 나쁜 질문 기록

**이후 단계**: Define 나머지(연결고리·역설·평가·문제 정의/HMW) → Develop(SCAMPER) → 정보 피드 v0 → Deliver.

## 아직 정하지 않은 것 (설정값으로 열어 둠)

- OpenAI 월 비용 상한 (`OPENAI_MONTHLY_BUDGET_USD`, 예시 20)
- 사용자별 하루 AI 질문 한도 (`DAILY_AI_QUESTION_LIMIT`, 예시 30)
- 질문 로그 학습 동의를 필수로 할지 (지금은 선택)
- 묶음 힌트를 자동으로 띄울지 (지금은 버튼을 눌러야 보임)
