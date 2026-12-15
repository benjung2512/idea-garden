import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import QuestionBubble from "../components/QuestionBubble";
import type { Card, Idea, Question } from "../types";

/** Discover 발산: 고른 주제(기록 하나) 안에서 문제 인식을 넓게 적는다. 카드마다 신선의 질문. */
export default function Discover({ idea, onNext }: { idea: Idea; onNext: () => void }) {
  const [cards, setCards] = useState<Card[]>([]);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    api.cards(idea.id).then(setCards);
  }, [idea.id]);

  async function save() {
    const text = draft.trim();
    if (!text) return;
    setSaving(true);
    try {
      const card = await api.addCard(idea.id, text);
      setCards((cs) => [card, ...cs]);
      setDraft("");
      inputRef.current?.focus();
    } finally {
      setSaving(false);
    }
  }

  async function saveAsCard(text: string) {
    const card = await api.addCard(idea.id, text);
    setCards((cs) => [card, ...cs]);
  }

  function replace(card: Card) {
    setCards((cs) => cs.map((c) => (c.id === card.id ? card : c)));
  }

  return (
    <section>
      <p className="muted small">
        이 주제에서 불편한 점을 최대한 넓게 적어 보세요. 누가, 언제, 어디서 불편한지 떠오르는 대로요. 카드를 누르면 신선이 질문해요.
      </p>
      <div className="composer">
        <textarea
          ref={inputRef}
          rows={2}
          value={draft}
          placeholder="이 주제에서 또 불편한 점"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              save();
            }
          }}
        />
        <button className="primary" disabled={saving || !draft.trim()} onClick={save}>
          적기
        </button>
      </div>

      <ul className="cards">
        {cards.map((c) => (
          <CardItem key={c.id} card={c} onCard={replace} onNewCard={saveAsCard} />
        ))}
      </ul>
      {cards.length >= 3 ? (
        <button className="ghost wide" onClick={onNext}>
          충분히 적었어요 → 비슷한 것끼리 묶기
        </button>
      ) : (
        <p className="muted small">세 가지 이상 적으면 다음 단계(묶기)로 갈 수 있어요.</p>
      )}
    </section>
  );
}

function CardItem({
  card,
  onCard,
  onNewCard,
}: {
  card: Card;
  onCard: (c: Card) => void;
  onNewCard: (text: string) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [questions, setQuestions] = useState<Question[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [savedAnswers, setSavedAnswers] = useState<number[]>([]);

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && questions.length === 0) {
      const qs = await api.cardQuestions(card.id);
      setQuestions(qs);
      if (qs.length === 0) await ask();
    }
  }

  async function ask() {
    setLoading(true);
    setError("");
    try {
      const q = await api.cardQuestion(card.id);
      setQuestions((qs) => [...qs, q]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "질문을 가져오지 못했어요");
    } finally {
      setLoading(false);
    }
  }

  function update(q: Question) {
    setQuestions((qs) => qs.map((x) => (x.id === q.id ? q : x)));
  }

  const last = questions[questions.length - 1];
  const canAskMore =
    !last || !!last.answer_text || last.feedback === "skip" || (last.question_type === "revert" && !!card.reverted_from);

  return (
    <li className="card">
      <div className="card-head" onClick={toggle}>
        <p>{card.text}</p>
        <div className="badges">
          {card.reverted_from && <span className="badge">되돌림</span>}
          {card.is_solution_form && !card.reverted_from && <span className="badge warn">해결책형</span>}
          <span className="muted small">{open ? "접기" : "질문 받기"}</span>
        </div>
      </div>
      {card.reverted_from && open && <p className="muted small">처음 쓴 문장: {card.reverted_from}</p>}
      {open && (
        <div className="thread">
          {questions.map((q) => (
            <div key={q.id}>
              <QuestionBubble
                question={q}
                onChange={update}
                afterAnswer={(qq) =>
                  qq.question_type === "concrete" && !savedAnswers.includes(qq.id) ? (
                    <button
                      className="link small"
                      onClick={async () => {
                        await onNewCard(qq.answer_text!);
                        setSavedAnswers((s) => [...s, qq.id]);
                      }}
                    >
                      + 이 답을 새 카드로 심기
                    </button>
                  ) : null
                }
              />
              {q.question_type === "revert" && !card.reverted_from && (
                <RevertSuggestion
                  suggestion={String(q.raw_output?.suggestion ?? "")}
                  onApply={async (text) => {
                    onCard(await api.revertCard(card.id, text));
                    await ask(); // 불편함으로 바꿨으니 바로 구체 질문으로
                  }}
                />
              )}
            </div>
          ))}
          {loading && <p className="muted small">신선이 생각하는 중…</p>}
          {error && <p className="error">{error}</p>}
          {canAskMore && !loading && (
            <button className="ghost" onClick={ask}>
              다른 질문 받기
            </button>
          )}
        </div>
      )}
    </li>
  );
}

/** 해결책형 카드를 불편함 문장으로 바꾸기 (AI 제안은 고쳐 쓸 수 있음) */
function RevertSuggestion({ suggestion, onApply }: { suggestion: string; onApply: (t: string) => Promise<void> }) {
  const [text, setText] = useState(suggestion);
  return (
    <div className="revert">
      <p className="small">불편함으로 바꿔 적어 볼까요? 고쳐 써도 돼요.</p>
      <textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} />
      <button className="primary" disabled={!text.trim()} onClick={() => onApply(text.trim())}>
        이 문장으로 바꾸기
      </button>
    </div>
  );
}
