import { useState } from "react";
import { ApiError } from "../api";
import QuestionBubble from "./QuestionBubble";
import type { Question } from "../types";

/** 질문 목록 + "질문 받기" 버튼 (역설·연결고리처럼 한 번에 하나씩 받는 질문) */
export default function AskList({
  questions,
  setQuestions,
  onAsk,
  askLabel,
  disabled,
  emptyText,
}: {
  questions: Question[];
  setQuestions: (f: (qs: Question[]) => Question[]) => void;
  onAsk: () => Promise<Question>;
  askLabel: string;
  disabled?: boolean;
  emptyText?: string;
}) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function ask() {
    setLoading(true);
    setError("");
    try {
      const q = await onAsk();
      setQuestions((qs) => [...qs, q]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "질문을 가져오지 못했어요");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="thread">
      {questions.length === 0 && emptyText && <p className="muted small">{emptyText}</p>}
      {questions.map((q) => (
        <QuestionBubble
          key={q.id}
          question={q}
          onChange={(nq) => setQuestions((qs) => qs.map((x) => (x.id === nq.id ? nq : x)))}
        />
      ))}
      {loading && <p className="muted small">신선이 생각하는 중…</p>}
      {error && <p className="error">{error}</p>}
      {!loading && (
        <button className="ghost" disabled={disabled} onClick={ask}>
          {askLabel}
        </button>
      )}
    </div>
  );
}
