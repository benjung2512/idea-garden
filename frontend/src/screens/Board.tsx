import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import Cards from "../components/Cards";
import { Loading } from "../components/Focus";
import type { Board as Space, BoardNote, BoardWay, Meeting, MeetingItem } from "../types";

/** 유형마다 화면에 보이는 글은 모두 여기서 바꾼다. 카드의 질문은 backend/config/decks.yaml */
const SPACE: Record<BoardWay, { act: string; end: string; done: string }> = {
  ideas: { act: "아이디어 떠올리기", end: "해 볼 아이디어", done: "이렇게 정하기" },
  choose: { act: "기준 세워 고르기", end: "고른 것", done: "이렇게 정하기" },
  think: { act: "생각 정리하기", end: "내 결론", done: "이렇게 정하기" },
  info: { act: "무엇을 알아볼지 좁히기", end: "알아낸 것", done: "다음 회의에 남기기" },
  talk: { act: "내 의견 정리하기", end: "다음 회의에서 할 말", done: "다음 회의에 남기기" },
};
export const boardAct = (way: BoardWay) => SPACE[way].act;
/** 남긴 한 줄의 이름 */
export const endOf = (i: MeetingItem) => SPACE[i.route && i.route.way !== "problem" ? i.route.way : "think"].end;

const SEARCH = [
  { name: "네이버", url: "https://search.naver.com/search.naver?query=" },
  { name: "구글", url: "https://www.google.com/search?q=" },
];
const failed = (e: unknown, else_: string) => (e instanceof ApiError ? e.message : else_);

/** 안건 하나를 푸는 화면. 막혀서 온 안건이라 맞는 카드가 바로 보이고, 적은 만큼만으로 언제든 한 줄로 끝낸다. */
export default function Board({
  item,
  way,
  onBack,
  onOther,
  onDone,
}: {
  item: MeetingItem;
  way: BoardWay;
  onBack: () => void;
  /** 이 방법이 안 맞으면 다음 방법으로 */
  onOther: () => Promise<unknown>;
  onDone: (m: Meeting) => void;
}) {
  const t = SPACE[way];
  const [space, setSpace] = useState<Space | null>(null);
  const [notes, setNotes] = useState<BoardNote[]>([]);
  const [error, setError] = useState("");
  const [line, setLine] = useState<string | null>(null); // null이면 아직 펼치는 중
  const [drafting, setDrafting] = useState(false);
  const [busy, setBusy] = useState(false);
  const saving = useRef<Promise<unknown>>(Promise.resolve()); // 적은 차례대로 저장한다
  const ending = useRef<HTMLFormElement>(null);

  useEffect(() => {
    let gone = false;
    api.board(item.id, way).then(
      (b) => !gone && (setSpace(b), setNotes(b.notes)),
      (e) => !gone && setError(failed(e, "연결이 끊겼어요. 다시 열어 주세요.")),
    );
    return () => {
      gone = true;
    };
  }, [item.id, way]);

  const closing = line !== null;
  useEffect(() => {
    if (closing) ending.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [closing]);

  function change(next: BoardNote[]) {
    setNotes(next);
    setError("");
    saving.current = saving.current.then(() => api.saveBoard(item.id, way, next)).catch((e) => setError(failed(e, "저장하지 못했어요. 연결을 확인하고 한 번 더 적어 주세요.")));
  }

  /** 적은 것으로 한 줄 초안을 받는다. 초안이 없어도 직접 적을 수 있다 */
  async function wrap() {
    setLine(space!.line);
    if (space!.line || !notes.length || way === "choose") return;
    setDrafting(true);
    try {
      await saving.current;
      const got = (await api.boardLine(item.id, way)).line;
      setLine((now) => (now === "" ? got : now)); // 그사이 적었으면 그대로 둔다
    } catch {
      /* 직접 적는다 */
    } finally {
      setDrafting(false);
    }
  }

  async function finish() {
    setBusy(true);
    setError("");
    try {
      await saving.current;
      onDone(await api.finishBoard(item.id, way, line!.trim()));
    } catch (e) {
      setError(failed(e, "저장하지 못했어요. 다시 해 주세요."));
      setBusy(false);
    }
  }

  const back = (
    <div className="focus-links">
      <button className="link small" onClick={onBack}>
        회의로 돌아가기
      </button>
    </div>
  );
  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );
  if (!space)
    return error ? (
      <section>
        {problem}
        {back}
      </section>
    ) : (
      <Loading text="펼치는 중…" />
    );

  const choosing = way === "choose" && space.choices.length > 0;
  return (
    <section>
      <div className="meet-now board">
        <div className="board-head">
          <p className="meet-badge">{t.act}</p>
          <button
            className="link small"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              await saving.current;
              await onOther();
              setBusy(false);
            }}
          >
            다른 방법으로
          </button>
        </div>
        <p className="board-item">{space.centre}</p>
        {way === "info" && (
          <p className="board-search">
            {SEARCH.map((s) => (
              <a key={s.name} className="link small" href={s.url + encodeURIComponent(item.text)} target="_blank" rel="noreferrer">
                {s.name}에서 찾기
              </a>
            ))}
          </p>
        )}
        <Cards
          id={`item-${item.id}-${way}`}
          cards={space.cards}
          deck={space.deck}
          notes={notes}
          onMore={async (asked) => {
            await saving.current;
            const got = await api.boardCards(item.id, way, asked);
            setSpace((was) => was && { ...was, cards: got.cards });
            return got.cards;
          }}
          onAdd={(text, card, ai) => change([...notes, { id: Math.max(0, ...notes.map((n) => n.id)) + 1, text, card, source: ai ? "ai" : "user" }])}
          onDrop={(id) => change(notes.filter((n) => n.id !== id))}
          onPick={way === "ideas" ? setLine : undefined}
          picked={line}
          busy={busy}
        />
        {choosing && (
          <div className="idea-cards">
            <p className="small muted">어느 쪽으로 할까요?</p>
            {space.choices.map((c) => (
              <button key={c} className={`choice${line === c ? " on" : ""}`} aria-pressed={line === c} onClick={() => setLine(c)}>
                <span>{c}</span>
              </button>
            ))}
          </div>
        )}
        {line === null ? (
          way !== "ideas" && (
            <button className={choosing ? "link small" : "primary wide"} onClick={wrap}>
              {choosing ? "다른 답 적기" : "한 줄로 남기기"}
            </button>
          )
        ) : (
          <form
            ref={ending}
            className="meet-form board-line"
            onSubmit={(e) => {
              e.preventDefault();
              if (line.trim()) finish();
            }}
          >
            <label htmlFor="board-line">{t.end}</label>
            <textarea id="board-line" rows={3} maxLength={500} value={line} placeholder={drafting ? "적은 것으로 초안을 쓰는 중…" : "한 줄로 적어요"} onChange={(e) => setLine(e.target.value)} />
            <button className="primary wide" disabled={busy || !line.trim()}>
              {t.done}
            </button>
          </form>
        )}
        {problem}
        {item.quote && item.quote !== item.text && (
          <details className="meet-extra">
            <summary className="small">회의에서 나온 말</summary>
            <blockquote className="meet-quote small muted">
              {item.quote.split("\n").map((q, i) => (
                <p key={i}>{q}</p>
              ))}
            </blockquote>
          </details>
        )}
      </div>
      {back}
    </section>
  );
}
