# 프롬프트

코드를 몰라도 질문 문구를 고치고 시험할 수 있도록 프롬프트를 파일로 뺐습니다.

- `common.md`: 모든 프롬프트 앞에 붙는 공통 규칙 (정원의 신선 말투, 답 주지 않기, 질문 하나, JSON 출력)
- `<이름>.yaml`: 프롬프트 하나

```yaml
id: concrete            # routing.yaml의 prompt 값과 같아야 함
version: 1              # 고칠 때마다 올린다 → question_logs.prompt_version 으로 버전별 반응 비교
stage: discover
question_type: concrete
temperature: 0.7
task: |                 # 이 프롬프트만의 지시 (시스템 프롬프트에 붙음)
user_template: |        # 사용자 메시지. {card_text} 같은 변수를 코드가 채움
output_schema:          # 모델이 지켜야 할 JSON 형식
fixed_questions:        # AI가 모두 실패하거나 비용 상한일 때 순서대로 보여 줄 고정 질문
```

| 파일 | 변수 |
|---|---|
| discover.yaml | `topic`, `lens_name`, `lens_goal`, `cards`, `qa` (갈래별 고정 질문은 `fixed_map`) |
| map_focus.yaml | `topic`, `outline` (map_keywords와 같은 모양) |
| map_keywords.yaml | `topic`, `focus` (사용자가 고른 중점, 없으면 "(없음)"), `outline` (임베딩으로 묶은 가지마다 줄인 문장 몇 개) |
| map_shorten.yaml | `topic`, `origin`, `used` (이미 쓰는 이름), `outline` (문장으로 남은 가지만) |
| map_details.yaml | `topic`, `outline` (가지마다 이름과 줄인 문장 몇 개) |
| map_problems.yaml | `topic`, `mains` (맵의 큰 가지 이름), `outline` (고른 가지마다 이름과 줄인 문장 두엇) |
| meeting_items.yaml | `held_on`, `people`, `lines` (번호 붙은 회의 문장) |
| meeting_options.yaml | `title`, `item`, `quote`, `decided`, `shown` (이미 보여 준 추천) |
| quick_sort·quick_pain·quick_problem.yaml | `topic`, `notes` (카드나 회의에서 한 말), `decided`, `picks` (앞 단계에서 고른 것), `shown` |
| trial.yaml | `topic`, `conclusion` (정한 결론), `notes` (회의에서 한 말) |
| unstick.yaml | `topic`, `stuck` (막힌 질문), `how` (바꾸는 방법), `notes` |
| concrete.yaml, revert.yaml, solution_detect.yaml | `card_text` |
| fivewhys.yaml | `cluster_name`, `statement`, `cards`, `history`, `depth` |

## 시험

Google AI Studio에 `common.md` + `task`를 시스템 지시로 붙여 넣고 바로 시험해도 되고,
`.env`에 키를 넣은 뒤 예시 세트 전체를 돌려도 됩니다.

```bash
cd backend
python -m scripts.prompt_eval concrete
python -m scripts.prompt_eval solution_detect          # 정답 일치율 출력
python -m scripts.prompt_eval 5whys --provider openai   # 제공사별 비교
```

결과는 `eval/results/`에 jsonl로 저장됩니다 (git에는 올리지 않음).
