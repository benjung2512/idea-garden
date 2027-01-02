import { useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError } from "../api";
import { useSaved } from "../resume";
import type { Card, CardNote } from "../types";

/**
 * 안건에 맞춘 질문 카드를 한 장씩 넘기며 떠오른 것을 담는다. 어느 상황이든 화면은 같고 카드 묶음만 다르다(backend/config/decks.yaml).
 * onPick이 있으면 담은 것 가운데 하나를 눌러 정한다.
 */
export default function Cards(p: {
  id: string;
  cards: Card[];
  /** 이 묶음의 카드 수 */
  deck: number;
  notes: CardNote[];
  /** 카드를 더 받는다. asked면 정해 둔 질문 대신 이 안건에 맞춘 카드로 바꾼다 */
  onMore: (asked: boolean) => Promise<Card[]>;
  onAdd: (text: string, card: string, fromAi: boolean) => unknown;
  onDrop: (id: number) => void;
  onPick?: (text: string) => void;
  picked?: string | null;
  busy?: boolean;
  /** 카드와 담은 것 사이 */
  children?: ReactNode;
}) {
  const [at, setAt] = useSaved(`${p.id}-card`, 0);
  const [text, setText] = useSaved(`${p.id}-card-text`, "");
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const [added, setAdded] = useState(false);
  const alive = useRef(true);
  const over = at >= p.deck;
  const card = p.cards[at];

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  async function more(asked = false) {
    setAsking(true);
    setError("");
    try {
      await p.onMore(asked);
    } catch (e) {
      if (alive.current) setError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 잠시 뒤 다시 해 주세요.");
    } finally {
      if (alive.current) setAsking(false);
    }
  }
  // 마지막 장을 볼 때 다음 카드를 미리 받아 둔다
  useEffect(() => {
    if (at >= p.cards.length - 1 && p.cards.length < p.deck && !asking && !error) more();
  }, [at, p.cards.length, asking, error]); // eslint-disable-line react-hooks/exhaustive-deps

  function next(kept: boolean) {
    setAdded(kept);
    setError("");
    setAt(at + 1);
  }
  async function add(t: string, fromAi: boolean) {
    if ((await p.onAdd(t, card?.name ?? "", fromAi)) === false) return;
    if (!fromAi) setText("");
    next(true);
  }

  return (
    <div className="idea-cards">
      {added && (
        <p className="small idea-added" role="status">
          🌱 담았어요{over ? "" : " · 다음 카드예요"}
        </p>
      )}
      {over ? (
        <div className="scamper">
          <p>카드를 다 봤어요.</p>
          <button className="link small" onClick={() => (setAdded(false), setAt(0))}>
            처음 카드부터 다시 보기
          </button>
        </div>
      ) : (
        <div className="scamper" aria-live="polite">
          {card ? (
            <>
              <span className="scamper-type">{card.name}</span>
              <h2>{card.ask}</h2>
              {card.example && (
                <button className="quick-branch maybe" disabled={p.busy} onClick={() => add(card.example, true)}>
                  <span>
                    <span className="quick-angle">예를 들면</span>
                    {card.example}
                  </span>
                  <span className="quick-mark" aria-hidden="true">
                    ＋
                  </span>
                </button>
              )}
              {card.fixed && (
                <button className="link small" disabled={asking} onClick={() => more(true)}>
                  {asking ? "맞추는 중…" : "AI에게 이 안건에 맞춰 달라고 하기"}
                </button>
              )}
              <form
                className="meet-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (text.trim()) add(text.trim(), false);
                }}
              >
                <textarea rows={2} maxLength={300} value={text} aria-label="떠오른 것" placeholder="떠오른 것을 짧게 적어요" onChange={(e) => setText(e.target.value)} />
                <button className="primary wide" disabled={p.busy || !text.trim()}>
                  담기
                </button>
              </form>
              <button className="ghost wide" onClick={() => next(false)}>
                🃏 다른 카드 보기
              </button>
            </>
          ) : error ? (
            <button className="ghost wide" onClick={() => more()}>
              카드 다시 받기
            </button>
          ) : (
            <p className="muted" role="status">
              이 안건에 맞는 카드를 만드는 중이에요…
            </p>
          )}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </div>
      )}
      {p.children}
      {p.notes.length > 0 && (
        <>
          <p className="small muted">{p.onPick ? `모은 아이디어 ${p.notes.length}개 · 마음에 드는 것을 누르면 정할 수 있어요` : `적어 둔 것 ${p.notes.length}개`}</p>
          <ul className="idea-list">
            {p.notes.map((n) => {
              const face = (
                <>
                  {n.card && !p.onPick && <span className="quick-angle">{n.card}</span>}
                  {n.text}
                </>
              );
              const on = !!p.onPick && p.picked === n.text;
              return (
                <li key={n.id} className={`quick-branch${on ? " on" : ""}`}>
                  {p.onPick ? (
                    <button className="idea-pick" aria-pressed={on} disabled={p.busy} onClick={() => p.onPick!(n.text)}>
                      {face}
                    </button>
                  ) : (
                    <span>{face}</span>
                  )}
                  <button aria-label={`${n.text} 빼기`} disabled={p.busy} onClick={() => p.onDrop(n.id)}>
                    ×
                  </button>
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
