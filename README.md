# 🌱 아이디어 정원 (Idea Garden)

일상에서 떠올린 불편함과 아이디어가 사라지지 않도록, **AI가 사용자에게 질문하며** 더블 다이아몬드
(Discover → Define → Develop → Deliver) 과정을 함께 걷는 앱입니다.

지금 저장소는 네 단계를 처음부터 끝까지 돌 수 있고, 정보 피드는 목업 버전(예시 사례 30개)입니다.

**흐름:** 메인(기록하기)에 불편함·아이디어를 자유롭게 쌓아 두고, 하나를 골라 **마인드맵**으로 먼저 넓게 펼칩니다.
마인드맵은 직접 만들거나, 다른 AI와 나눈 대화를 텍스트 파일로 넣어 자동으로 만들 수 있습니다.
마인드맵의 가지 하나를 골라 "이 생각 키우기"를 누르면 그 가지를 주제로 더블 다이아몬드가 시작됩니다.
충분히 펼쳤다면 첫 번째 다이아(발견·정의)를 건너뛰고 바로 발전 단계로 갈 수도 있습니다. 건너뛸지는 앱이 권하지 않고 사용자가 정합니다. 발견 단계에서 그 주제의 문제 인식을
넓게 발산하고, 정의 단계에서 발산한 것들을 비슷한 것끼리 묶어 수렴합니다.

| 단계 | 화면 | 사용자가 하는 일 | AI가 하는 일 |
|---|---|---|---|
| (메인) | 기록하기 | 떠오른 불편함·아이디어를 바로 적기, 키울 것 고르기 | 없음 |
| (마인드맵) | 마인드맵 | 가지 더하기·고치기·옮기기, 주제가 될 가지와 가져갈 생각 고르기, 어느 다이아부터 갈지 고르기 | 글을 3단계(중심 주제/큰 가지/작은 가지)로 나누기 (서버 안 작은 모델로 묶고, 사용자가 켜 두면 묶음마다 범용 AI가 핵심 키워드를 붙임) |
| Discover | 키우기 → 1. 발견 | 고른 주제에서 문제 인식을 넓게 적기, 질문에 답한 것을 카드로 심기, 현장 미션(동료에게 묻기·검색·직접 지켜보기)을 하고 결과를 카드로 | 다섯 갈래(가정 꺼내기·누가 겪나·언제·어디서·어떻게 버티나·확인할 일)를 돌아가며 주제 단위 질문, 카드별로는 구체 질문·해결책형 되돌리기 |
| Define | 키우기 → 2. 정의 → 들여다보기 | 직접 묶기, 한 문장, 5개 기준 점수, 문제 정의·HMW 쓰기 | 요청 시 가까운 카드, 5Whys·역설·연결고리 질문, 점수 의견, 문제 정의 초안 |
| Develop | 키우기 → 3. 발전·전달 → 해결책 | 질문 없이 해결책부터 자유롭게 쓰기 | 막혔을 때만 '생각 넓히기' 질문 하나 (`widen.yaml`, 적은 해결책이 아니라 풀 문제에 맞춘 질문). SCAMPER 카드 한 장씩, 비슷한 해결책 정리(임베딩) |
| Deliver | 키우기 → 3. 발전·전달 → 고르기·테스트·카드 | NUF 점수, 가정 체크, 가장 작은 테스트(가설·할 일·성공 기준·실패하면 갈 곳) → 며칠 뒤 결과·배운 것·유지/수정/버리기, 한 문장 다듬기 | 가정 3~5개 제안, 한 문장 초안(막혔을 때만) |
| 정보 피드 | 키우기 → 비슷한 사례 / 사례 둘러보기 | 사례 펼쳐 보기, 도움 여부 | 문제 정의와 본질이 비슷한 사례 3개 (임베딩, light) |

**공통 원칙 (2026-12 더블 다이아몬드 공부에서 정한 것)**
- 화면 하나에 생각 하나: 질문 화면엔 그 질문만, 현장 미션 화면엔 그 미션만. 목록·도구·다른 길은 아래 작은 링크로만 (`components/Focus.tsx`).
- AI는 질문과 도구 제안만 한다. 카드는 사용자 말 그대로 저장하고, 무엇을 고를지는 사용자가 정한다. AI 초안은 "막혔어요"를 눌렀을 때만.
- 질문마다 "막혔어요" → 그 자리에 맞는 도구(최근 장면 떠올리기·현장 미션·5 Whys·평가 기준·왜/어떻게 사다리·SCAMPER·다른 분야에서 빌려오기·가장 위험한 가정·사람이 흉내 내 보기). 답에 "모르겠어요"를 쓰면 도구가 먼저 열린다.
- 키우는 중에는 어느 단계에서든 맨 위 "✎ 생각 메모"로 질문과 상관없이 떠오른 생각을 그 주제에 남긴다(`source=memo`, 적은 단계 함께). 메모는 발견 카드와 같은 곳에 쌓여 정의에서 함께 묶을 수 있고, "정의로 넘어가자"는 제안 기준에는 세지 않는다.
- 주제와 다른 아이디어면 같은 창의 "새 아이디어로 따로 심기"로 메인 기록에 출처(주제·단계)와 함께 쌓인다.
- 메인 위 "해 볼 일"에 아직 안 한 현장 미션과 결과를 물어볼 때가 된 테스트가 뜬다.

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
4. `OPENAI_MONTHLY_BUDGET_USD`(월 5달러로 결정)를 OpenAI 콘솔 프로젝트 예산과 같은 값으로

### 실제 임베딩(multilingual-e5-small) 켜기

```bash
pip install torch --index-url https://download.pytorch.org/whl/cpu   # CPU 전용 torch
pip install -r requirements-ml.txt
python -m scripts.embed_benchmark     # 0단계: CPU에서 문장 하나당 속도 측정
```
그다음 `.env`에서 `EMBEDDER=e5`. 서버 시작 시 모델을 한 번만 로드합니다(첫 실행 때 Hugging Face에서 내려받음).

회의 기능은 회의 글을 OpenAI로만 보냅니다(무료 Gemini로는 보내지 않음). `OPENAI_CREDIT_USD`(기본 5)는 지금까지 충전한 크레딧의 합계입니다.
앱이 쓴 돈의 누적이 80%에 이르면 회의 탭에 알리고, 다 쓰면 OpenAI 호출을 멈춥니다. 다시 충전하면 GitHub 저장소 변수 `OPENAI_CREDIT_USD`를 새 합계로 올립니다.
앱 밖에서 쓴 돈은 세지 못하므로 OpenAI 콘솔에서 자동 충전을 끄고 지출 알림과 한도도 따로 걸어 두세요.

### 마인드맵 자동 생성 모델 켜기

```bash
cd backend && python scripts/fetch_mindmap_model.py   # 약 40MB, models/mindmap/ 에 받는다
```
없어도 동작하지만 묶는 품질이 떨어집니다. 배포 이미지(Dockerfile, Dockerfile.render)에는 들어 있습니다.
소제목이 없는 글을 기본으로 봅니다. 문단(빈 줄) → 이야기가 바뀌는 말("또 하나는") → 문장의 뜻 순서로 가지를 나누고,
가지 제목은 형태소 분석기(mecab-ko)로 원문의 문장을 50자 안으로 줄여 짓습니다.
글을 읽으면 먼저 장들을 3~5개 중점으로 묶어 보여 줍니다(`/mindmaps/focuses`). 중점은 모두 큰 가지가 되고, 장과 장의 내용이 그 아래로 들어갑니다. 사용자가 고른 중점은 속까지 펼치고, 나머지는 장까지만 펼쳐 둡니다.
"AI로 핵심 키워드만 뽑기"를 켜면 줄인 문장 일부를 범용 AI에 두 번(중점, 키워드) 보냅니다. 끄면 밖으로 나가는 글이 없습니다(`keywords.py`).
가지를 더하고·고치고·옮기고·지운 것은 최근 20번까지 되돌릴 수 있습니다(`mindmap_edits`).
녹음을 옮긴 글은 띄어쓰기와 문장 끝을 규칙으로 다듬고(`extract/spoken.py`), 인사·진행 말은 가지에서 뺍니다(`words.is_chatter`). 잘못 들은 낱말은 AI를 켰을 때 이름에서만 바로잡습니다.
분석기 설치 파일은 파이썬 3.12까지만 있어, 3.13부터는 제목이 문장 앞부분으로 나옵니다.
글을 읽는 규칙은 `app/services/mindmap/parse.py`, 제목 짓기는 `words.py`, 층과 가지 수는 `build.py` 맨 위 값에서 고칩니다.

### 음성·손글씨 읽기 켜기

마인드맵 탭에 메모 글(txt, md), AI와 나눈 대화 문서(docx, pdf, hwpx, PDF는 80MB까지, 스캔하거나 손으로 쓴 쪽은 30쪽까지), 녹음(m4a, mp3, wav 등), 손글씨 사진을 넣으면
글로 바꾸고, 사용자가 확인·수정한 글로 마인드맵을 만듭니다. 글로 바꾸고 묶는 일은 서버 안의 작은 모델로 합니다. 'AI로 핵심 키워드만 뽑기'를 켜면 가지마다 줄인 문장 몇 개가 범용 AI로 갑니다. 끄면 외부로 보내지 않습니다.
글과 문서는 바로 되고, 음성·손글씨는 모델을 받아야 켜집니다(없으면 화면에서 그 종류가 꺼집니다).

```bash
cd backend && pip install -r requirements-ocr.txt -r requirements-stt.txt
python scripts/fetch_extract_models.py                # 손글씨 15MB + 음성 240MB, models/extract/ 에 받는다
```

| | 모델 | 실측 (2026-12-23) | 최대 메모리 |
|---|---|---|---|
| 손글씨 | PP-OCR 줄 찾기 + [korean-handwriting-rec](https://github.com/VerifiedIdiot/korean-handwriting-rec) (Apache-2.0) | 또박또박 쓴 5장: 글자 오류 약 2%. 흘려 쓴 메모는 더 많이 틀림 | 약 400MB, `OCR_LOW_MEMORY=1`이면 약 250MB |
| 음성 | [SenseVoice-Small](https://github.com/FunAudioLLM/SenseVoice) (Alibaba FunASR, FunASR Model License 1.1) + Silero VAD (MIT) | 낭독 100문장: 글자 오류 8%. 작은 목소리가 섞인 3분 녹음: 12% | 약 500MB |

- 파일은 처리 직후 지우고, 읽은 글은 앱이 받아 간 뒤 서버 메모리에서 지웁니다(DB에 남기지 않음).
- 한 번에 하나씩 별도 프로세스로 처리합니다(`app/services/extract/`). 작업 목록이 서버 메모리에 있으니 uvicorn worker는 하나로 둡니다.
- Render 임시 서버(512MB)에는 음성 모델이 들어가지 않아 음성만 꺼 두었습니다. Oracle용 `Dockerfile`에는 둘 다 있습니다.

### 테스트

```bash
cd backend && pytest -q                        # sqlite로 빠르게
TEST_DATABASE_URL=postgresql+psycopg://idea:idea@localhost:5432/idea_test pytest -q   # 실제 PostgreSQL로
cd frontend && npm run build                   # 타입 검사 + 빌드
```
PR을 올리면 GitHub Actions가 둘 다 자동으로 돌립니다 (`.github/workflows/ci.yml`).

---

### 서버 없는 체험판 (폰에서 링크로 보기)

```bash
cd frontend
npm run dev:demo      # 로컬에서 체험판 모드로 띄우기
npm run build:demo    # dist-demo/ 에 정적 파일 생성 (어디든 올리면 됨)
```

- 백엔드 대신 `src/demo/mockApi.ts`가 브라우저 안에서 모든 API를 흉내 낸다. AI 질문은 프롬프트의 고정 질문, 정보 피드는 `data/feed_seed/mock_cases.csv`(지어 쓴 예시)를 쓴다.
- 기록은 그 브라우저의 localStorage에만 남고, 상단 "처음부터"를 누르면 지워진다.
- 서비스 워커(PWA)는 끈다. 초대 코드 입력은 숨긴다.
- 백엔드 API를 바꾸면 `mockApi.ts`도 같이 고쳐야 체험판이 깨지지 않는다.

## 구조

```
idea-garden/
├─ backend/                 Python FastAPI
│  ├─ app/
│  │  ├─ main.py            앱 진입점, 라우터 등록, 시작 시 모델 로드
│  │  ├─ models.py          DB 테이블 (계획서의 데이터 구조, feed_items 제외)
│  │  ├─ schemas.py         API 입출력 형식
│  │  ├─ deps.py            전역 객체 조립 (임베딩, 라우터, 프롬프트, LLM 클라이언트)
│  │  ├─ router.py          라우팅 표(config/routing.yaml) 읽기 → question_type별 등급
│  │  ├─ prompts.py         prompts/ 파일 읽기·조립
│  │  ├─ api/               HTTP 엔드포인트 (auth, discover, define, define_more, develop, deliver, questions)
│  │  ├─ services/questions.py  질문 파이프라인(ask), 구조화 출력(generate_structured), SCAMPER(ask_scamper)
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
│     ├─ styles.css         디자인 시스템 (토큰·버튼·카드 한 벌, 아래 'UI 규칙')
│     ├─ screens/           Login, Notes(기록하기), Journeys(키우기 목록·단계), Discover(1. 발견), Define(2. 정의), ClusterDetail(들여다보기), Grow(3. 발전·전달)
│     └─ components/        QuestionBubble, AskList, FiveWhysPanel, Scale(1~5점), OneLine(한 문장 카드)
├─ data/feed_seed/          정보 피드 사례 CSV (지금은 목업 예시 30개, 서버 시작 때 피드가 비어 있으면 자동 적재)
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
| GET/POST | `/api/ideas[?growing=true\|false]` | 메인 기록 목록 / 저장 (원문만, AI 없음) |
| POST | `/api/extract?name=파일이름` | 파일 → 글 작업 시작 (본문은 파일 그대로) |
| GET/DELETE | `/api/extract/{id}` | 작업 상태와 읽은 글 / 받아 간 뒤 지우기 |
| GET | `/api/extract/options` | 이 서버에서 음성·손글씨를 읽을 수 있는지 |
| GET/PATCH/DELETE | `/api/ideas/{id}` | 기록 하나 (키우는 중인 기록은 못 지움) |
| POST | `/api/ideas/{id}/grow` | 이 기록으로 더블 다이아몬드 시작, 기록 문장이 첫 발견 카드가 됨 |
| GET/POST | `/api/ideas/{id}/cards` | 발견 단계 카드 목록 / 추가 (임베딩, 질문에 답한 카드면 `question_log_id`·`lens`) |
| POST | `/api/ideas/{id}/memos` | 생각 메모 (아무 단계에서나, `stage` 함께). 고치기·지우기는 `/api/cards/{id}` |
| GET/POST | `/api/ideas/{id}/discover` | 발견 단계 갈래 질문 목록 / 받기 (`lens` 비우면 가장 덜 물어본 갈래) |
| POST | `/api/cards/{id}/question` | 다음 질문 (해결책형이면 revert, 아니면 concrete) |
| POST | `/api/cards/{id}/revert` | 해결책형 → 불편함 문장으로 (원문은 reverted_from) |
| GET/POST | `/api/ideas/{id}/clusters` | 이 주제의 묶음 목록 / 만들기 |
| PATCH/DELETE | `/api/clusters/{id}` | 묶음 이름·한 문장·삭제 |
| POST/DELETE | `/api/clusters/{id}/members` | 카드 넣기/빼기 (같은 주제의 카드만, added_by: user/hint) |
| GET | `/api/clusters/{id}/hints` | 같은 주제에서 가까운 카드 3개 (요청할 때만) |
| GET/POST | `/api/clusters/{id}/fivewhys[/next]` | 5Whys 상태 / 다음 질문 |
| GET/POST | `/api/clusters/{id}/paradox` | 역설 질문 목록 / 받기 |
| GET/POST | `/api/links[?idea_id=]` | 연결고리 질문 목록 / 받기 (같은 주제의 `cluster_ids` 2개 이상) |
| GET/PUT | `/api/clusters/{id}/evaluation` | 5개 기준 점수 (사용자) |
| POST | `/api/clusters/{id}/evaluation/ai` | AI 의견 (사용자가 다 매긴 뒤에만, AI엔 사용자 점수를 안 보냄) |
| GET/POST | `/api/clusters/{id}/definition` | 문제 정의 버전 목록 / 새 버전 저장 (source: user·ai·edited) |
| POST | `/api/clusters/{id}/definition/draft` | 문제 정의·HMW 초안 (저장 안 함) |
| GET | `/api/definitions[?idea_id=]` | 묶음별 최신 문제 정의 |
| GET/POST | `/api/definitions/{id}/solutions` | 해결책 (SCAMPER 카드 답이면 `question_log_id`) |
| PATCH/DELETE | `/api/solutions/{id}` | 해결책 고치기·지우기 |
| GET/POST | `/api/definitions/{id}/scamper` | SCAMPER 카드 목록 / 받기 (안 받은 유형부터) |
| POST | `/api/definitions/{id}/solutions/group` | 비슷한 해결책 묶기 (group_id) |
| GET | `/api/definitions/{id}/scores` | 해결책별 NUF·가정 |
| PUT | `/api/solutions/{id}/score` | NUF 점수, 가정 체크리스트 저장 |
| POST | `/api/solutions/{id}/assumptions/ai` | AI 가정 제안 (기존 목록 뒤에 붙임) |
| POST | `/api/definitions/{id}/cards/draft` | 한 문장 카드 초안 |
| GET/POST | `/api/definitions/{id}/cards` | 한 문장 카드 버전 / 저장 (style JSON) |
| GET | `/api/one-line-cards` | 내 정원 (문제 정의별 최신 카드) |
| GET | `/api/feed?tag=` | 사례 둘러보기 |
| GET | `/api/definitions/{id}/feed` | 비슷한 사례 3개 (보여 준 기록 shown 저장) |
| POST | `/api/feed/{id}/reaction` | open / helpful / not_helpful |
| POST | `/api/questions/{id}/answer`, `/feedback` | 답하기, 좋아요/별로/건너뛰기 |

자세한 형식은 서버를 켜고 `http://localhost:8000/docs`.

## UI 규칙

[taste-skill](https://github.com/Leonxlnx/taste-skill)의 디자인 시스템 규칙을 앱 화면에 맞게 가져왔습니다
(이 스킬은 원래 랜딩 페이지용이라, 페이지 구성 규칙은 빼고 시스템 규칙만). 모두 `frontend/src/styles.css` 맨 위 토큰에 있습니다.

- 팔레트 "Clay and pine": 바탕 `#efe9e0`, 한 단계 `#e2d9cb`, 글자 `#22261f`, 보조 `#5f6158`, 강조 `#2e5b44` 하나
- 화면 90~95%는 무채색, 강조색은 주 버튼·포커스·선택 표시에만. 보라 계열은 쓰지 않음
- 간격 4·8·12·16·24·32·48·64, 모서리 10/16/24 + 버튼은 알약형, 버튼(채움·테두리·글자)·카드·헤어라인 한 벌씩
- 본문 16px 이상, 13px 미만 글자 없음, 터치 영역 44px, 한글 글꼴 Pretendard(내장)
- 모션: 버튼 hover 시 1px 위로, 누르면 1px 아래·0.985배 (150/120/90ms), 링크 카드 2px. 정밀 포인터에서만, 모션 줄이기 설정이면 정지
- 버튼 문구는 동사 + 목적어 ("카드 심기", "질문 받기")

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
| 정보 피드 실제 사례 수집·적재 | 박성철 | `data/feed_seed/`, `scripts/load_feed.py` |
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

**이후 단계**: 정보 피드 목업 사례를 실제 사례 30~50개로 교체(`python -m scripts.load_feed <csv> --real`) → 베타 운영 준비(리워드, 푸시, 개인정보 동의) → 경량화 전환.

## 아직 정하지 않은 것 (설정값으로 열어 둠)

- 사용자별 하루 AI 질문 한도 (`DAILY_AI_QUESTION_LIMIT`, 예시 30)
- 질문 로그 학습 동의를 필수로 할지 (지금은 선택)
- 묶음 힌트를 자동으로 띄울지 (지금은 버튼을 눌러야 보임)
