import { useState } from "react";
import { api } from "../api";
import type { Question } from "../types";

interface Props {
  question: Question;
  onChange: (q: Question) => void;
  /** 답한 뒤 아래에 보여 줄 추가 동작 (예: 답을 새 카드로) */
  afterAnswer?: (q: Question) => React.ReactNode;
}

/** 정원의 신선이 던진 질문 하나. 답하기 + 좋아요/별로/건너뛰기 (question_logs에 기록) */
export default function QuestionBubble({ question: q, onChange, afterAnswer }: Props) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit() {
    if (!text.trim()) return;
    setBusy(true);
    try {
      onChange(await api.answer(q.id, text.trim()));
      setText("");
    } finally {
      setBusy(false);
    }
  }

  async function rate(f: "like" | "dislike" | "skip") {
    onChange(await api.feedback(q.id, f));
  }

  const skipped = q.feedback === "skip" && !q.answer_text;

  return (
    <div className={`bubble ${skipped ? "skipped" : ""}`}>
      <div className="bubble-q">
        <span className="sage">🧙</span>
        <p>{q.question_text}</p>
      </div>
      {q.answer_text ? (
        <p className="bubble-a">{q.answer_text}</p>
      ) : skipped ? (
        <p className="muted small">건너뛴 질문</p>
      ) : (
        <div className="answer-row">
          <textarea
            rows={2}
            value={text}
            placeholder="떠오르는 대로 적어 보세요"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
            }}
          />
          <button className="primary" disabled={busy || !text.trim()} onClick={submit}>
            답하기
          </button>
        </div>
      )}
      <div className="rate">
        <button className={q.feedback === "like" ? "on" : ""} onClick={() => rate("like")} title="좋은 질문">
          👍
        </button>
        <button className={q.feedback === "dislike" ? "on" : ""} onClick={() => rate("dislike")} title="별로인 질문">
          👎
        </button>
        {!q.answer_text && !skipped && (
          <button className="link small" onClick={() => rate("skip")}>
            건너뛰기
          </button>
        )}
        {q.model_provider === "fixed" && <span className="muted small">기본 질문</span>}
      </div>
      {q.answer_text && afterAnswer?.(q)}
    </div>
  );
}
