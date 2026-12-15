import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import QuestionBubble from "../components/QuestionBubble";
import Missions, { type MissionSeed } from "../components/Missions";
import { looksGuess } from "../components/StuckHelp";
import type { Card, Idea, Lens, Question } from "../types";
import { LENSES, LENS_KO } from "../types";
import { DISCOVER_TOOLS } from "../stuck";

/** Discover 발산: 고른 주제(기록 하나) 안에서 문제 인식을 넓게 적는다. 카드마다 신선의 질문. */
export default function Discover({ idea, onNext }: { idea: Idea; onNext: () => void }) {
  const [cards, setCards] = useState<Card[]>([]);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [seed, setSeed] = useState<MissionSeed | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const missionsRef = useRef<HTMLDivElement>(null);

  function reloadCards() {
    api.cards(idea.id).then(setCards);
  }
  useEffect(reloadCards, [idea.id]);

  /** 질문에서 현장 미션 만들기로: 미션 칸을 열고 그쪽으로 스크롤 */
  function toMission(q?: Question) {
    setSeed((s) => ({ question: q?.question_text, question_log_id: q?.id, n: (s?.n ?? 0) + 1 }));
    setTimeout(() => missionsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
  }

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

  async function saveAsCard(text: string, from?: { question_log_id?: number }) {
    const card = await api.addCard(idea.id, text, from);
    setCards((cs) => [card, ...cs]);
  }

  function replace(card: Card) {
    setCards((cs) => cs.map((c) => (c.id === card.id ? card : c)));
  }

  return (
    <section>
      <Guide idea={idea} cardTexts={cards.map((c) => c.text)} onSave={saveAsCard} onMission={toMission} />

      <div ref={missionsRef}>
        <Missions idea={idea} seed={seed} onCard={reloadCards} />
      </div>

      <h3>발견한 문제 인식</h3>
      <div className="composer">
        <textarea
          ref={inputRef}
          rows={2}
          value={draft}
          placeholder="직접 떠오른 불편함·관찰도 적어 두세요"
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
          <CardItem key={c.id} card={c} onCard={replace} onNewCard={saveAsCard} onMission={toMission} />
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
  onMission,
}: {
  card: Card;
  onCard: (c: Card) => void;
  onNewCard: (text: string) => Promise<void>;
  onMission: (q?: Question) => void;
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
          {card.lens && <span className="badge lens">{LENS_KO[card.lens]}</span>}
          {card.reverted_from && <span className="badge">되돌림</span>}
          {card.is_solution_form && !card.reverted_from && <span className="badge">해결책 모양</span>}
          <span className="muted small">{open ? "접기" : "이 카드 파고들기"}</span>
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
                stuck={DISCOVER_TOOLS(() => onMission(q))}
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

/** 해결책 모양 카드를 불편함 문장으로 바꾸기. 사용자가 직접 쓰고, 신선의 예시는 원할 때만 가져온다. */
function RevertSuggestion({ suggestion, onApply }: { suggestion: string; onApply: (t: string) => Promise<void> }) {
  const [text, setText] = useState("");
  return (
    <div className="revert">
      <p className="small">이 아이디어 밑에 있는 불편함을 내 말로 적어 볼까요?</p>
      <textarea rows={2} value={text} placeholder="그때 무엇이 불편했나요?" onChange={(e) => setText(e.target.value)} />
      {suggestion && !text && (
        <button className="link small" onClick={() => setText(suggestion)}>
          막히면 신선의 예시 가져오기
        </button>
      )}
      <button className="primary" disabled={!text.trim()} onClick={() => onApply(text.trim())}>
        이 문장으로 바꾸기
      </button>
    </div>
  );
}

/** 주제 단위 발견 질문: 다섯 갈래를 돌아가며 묻고, 답을 카드로 심는다. */
function Guide({
  idea,
  cardTexts,
  onSave,
  onMission,
}: {
  idea: Idea;
  cardTexts: string[];
  onSave: (text: string, from: { question_log_id: number }) => Promise<void>;
  onMission: (q?: Question) => void;
}) {
  const [qs, setQs] = useState<Question[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    api.discoverList(idea.id).then(setQs);
  }, [idea.id]);

  async function ask(lens?: Lens) {
    setLoading(true);
    setError("");
    try {
      const q = await api.discoverAsk(idea.id, lens);
      setQs((xs) => [...xs, q]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "질문을 가져오지 못했어요");
    } finally {
      setLoading(false);
    }
  }

  const lensOf = (q: Question) => (q.raw_output?.lens as Lens | undefined) ?? "assumption";
  const answered = (k: Lens) => qs.filter((q) => lensOf(q) === k && q.answer_text).length;
  const last = qs[qs.length - 1];
  const canNext = !last || !!last.answer_text || last.feedback === "skip";
  const shown = showAll ? qs : qs.slice(-2);

  return (
    <div className="guide">
      <h3>신선과 넓혀 보기</h3>
      <p className="muted small">
        발견 단계는 문제를 안다고 가정하지 않고 넓게 알아보는 단계예요. 다섯 갈래로 물어볼게요. 갈래를 눌러 골라도 돼요.
      </p>
      <div className="lens-row">
        {LENSES.map((l) => (
          <button
            key={l.key}
            className={`lens-pill${answered(l.key) ? " on" : ""}`}
            disabled={loading}
            onClick={() => ask(l.key)}
            title={l.hint}
          >
            <span>{l.label}</span>
            {answered(l.key) > 0 && <span className="lens-n">{answered(l.key)}</span>}
          </button>
        ))}
      </div>
      {qs.length > 2 && !showAll && (
        <button className="link small" onClick={() => setShowAll(true)}>
          이전 질문 {qs.length - 2}개 보기
        </button>
      )}
      <div className="thread">
        {shown.map((q) => (
          <div key={q.id}>
            <span className="badge lens">{LENS_KO[lensOf(q)]}</span>
            <QuestionBubble
              question={q}
              onChange={(nq) => setQs((xs) => xs.map((x) => (x.id === nq.id ? nq : x)))}
              stuck={DISCOVER_TOOLS(() => onMission(q))}
              afterAnswer={(qq) => (
                <div className="row">
                  {qq.answer_text && !cardTexts.includes(qq.answer_text) ? (
                    <button className="link small" onClick={() => onSave(qq.answer_text!, { question_log_id: qq.id })}>
                      + 이 답을 문제 인식 카드로 심기
                    </button>
                  ) : (
                    <span className="muted small">카드로 심었어요</span>
                  )}
                  {(lensOf(qq) === "verify" || looksGuess(qq.answer_text ?? "")) && (
                    <button className="link small" onClick={() => onMission(qq)}>
                      + 직접 확인할 현장 미션으로
                    </button>
                  )}
                </div>
              )}
            />
          </div>
        ))}
      </div>
      {loading && <p className="muted small">신선이 생각하는 중…</p>}
      {error && <p className="error">{error}</p>}
      {canNext && !loading && (
        <button className={qs.length ? "ghost" : "primary"} onClick={() => ask()}>
          {qs.length ? "다음 질문 받기" : "첫 질문 받기"}
        </button>
      )}
    </div>
  );
}
