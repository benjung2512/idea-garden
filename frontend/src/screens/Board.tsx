import { useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError } from "../api";
import { Loading } from "../components/Focus";
import SpreadMap from "../components/SpreadMap";
import { useSaved } from "../resume";
import type { Board as Space, BoardNote, BoardSide, ItemWay, Meeting, MeetingItem, Stuck } from "../types";

/** 유형마다 화면에 보이는 글은 모두 여기서 바꾼다 */
const SPACE: Record<ItemWay, { name: string; act: string; write: string; end: string; done: string }> = {
  problem: { name: "문제부터 찾기", act: "문제부터 찾기", write: "겪은 일이나 걸리는 점 적기", end: "풀고 싶은 문제", done: "이 문제로 아이디어 떠올리기" },
  ideas: { name: "아이디어 떠올리기", act: "아이디어 떠올리기", write: "해 볼 만한 것 적기", end: "해 볼 아이디어", done: "이렇게 정하기" },
  choose: { name: "비교해서 고르기", act: "비교해서 고르기", write: "", end: "고른 것과 이유", done: "이렇게 정하기" },
  info: { name: "알아보기", act: "알아보고 적기", write: "찾은 내용이나 링크, 내 생각 적기", end: "알아낸 것", done: "다음 회의에 남기기" },
  talk: { name: "내 의견 정리하기", act: "내 의견 정리하기", write: "", end: "다음 회의에서 할 말", done: "다음 회의에 남기기" },
};
export const boardAct = (way: ItemWay) => SPACE[way].act;
export const boardEnd = (way: ItemWay) => SPACE[way].end;

const OPINION: { side: BoardSide; name: string }[] = [
  { side: "mine", name: "내 생각" },
  { side: "why", name: "그렇게 생각하는 이유" },
  { side: "other", name: "상대가 걱정하는 점" },
  { side: "give", name: "양보할 수 있는 점" },
];
const SEARCH = [
  { name: "네이버", url: "https://search.naver.com/search.naver?query=" },
  { name: "구글", url: "https://www.google.com/search?q=" },
];
const URL_IN = /https?:\/\/\S+/;
const host = (url: string) => {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "링크";
  }
};
const failed = (e: unknown, else_: string) => (e instanceof ApiError ? e.message : else_);

/** 안건 하나를 펼치는 공간. 직접 적는 것이 먼저고, AI는 "막혔어요"를 누르거나 한 줄로 남길 때만 나선다. */
export default function Board({ item, way, onBack, onDone }: { item: MeetingItem; way: ItemWay; onBack: () => void; onDone: (m: Meeting) => void }) {
  const t = SPACE[way];
  const [space, setSpace] = useState<Space | null>(null);
  const [notes, setNotes] = useState<BoardNote[]>([]);
  const [error, setError] = useState("");
  const [pick, setPick] = useState<number | null>(null); // 맵에서 누른 가지, 비교에서 고른 답
  const [helping, setHelping] = useState(false);
  const [help, setHelp] = useState<Stuck | null>(null);
  const shown = useRef<string[]>([]);
  const [line, setLine] = useState<string | null>(null); // null이면 아직 펼치는 중
  const [drafting, setDrafting] = useState(false);
  const [busy, setBusy] = useState(false);
  const saving = useRef<Promise<unknown>>(Promise.resolve()); // 적은 차례대로 저장한다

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

  function change(next: BoardNote[]) {
    setNotes(next);
    setError("");
    saving.current = saving.current.then(() => api.saveBoard(item.id, way, next)).catch((e) => setError(failed(e, "저장하지 못했어요. 연결을 확인하고 한 번 더 적어 주세요.")));
  }
  /** 줄마다 하나씩. 링크만 있는 줄은 바로 앞 생각에 붙인다 */
  function add(text: string, side: BoardSide = "", under: number | null = null, source: BoardNote["source"] = "user") {
    const fresh: BoardNote[] = [];
    let id = Math.max(0, ...notes.map((n) => n.id));
    for (const raw of text.split("\n")) {
      const link = raw.match(URL_IN)?.[0] ?? "";
      const words = raw.replace(link, "").trim();
      const last = fresh[fresh.length - 1];
      if (!words && !link) continue;
      if (!words && last && !last.link) last.link = link;
      else fresh.push({ id: ++id, text: (words || host(link)).slice(0, 300), side, under, link, source });
    }
    if (fresh.length) change([...notes, ...fresh]);
  }
  const edit = (id: number, text: string) => change(notes.map((n) => (n.id === id ? { ...n, text: text.slice(0, 300), source: "user" } : n)));
  function drop(id: number) {
    const gone = new Set([id]);
    notes.forEach((n) => n.under !== null && gone.has(n.under) && gone.add(n.id));
    if (pick !== null && gone.has(pick)) setPick(null);
    change(notes.filter((n) => !gone.has(n.id)));
  }

  async function stuck() {
    setHelping(true);
    setError("");
    try {
      await saving.current;
      const got = await api.boardStuck(item.id, way, shown.current);
      shown.current = [...shown.current, got.text].slice(-20);
      setHelp(got);
    } catch (e) {
      setError(failed(e, "연결이 끊겼어요. 잠시 뒤 다시 눌러 주세요."));
    } finally {
      setHelping(false);
    }
  }

  async function wrap() {
    if (way === "choose") {
      const it = notes.find((n) => n.id === pick);
      const good = notes.filter((n) => n.under === pick && n.side === "good").map((n) => n.text);
      return setLine(it ? it.text + (good.length ? ` (${good.slice(0, 2).join(", ")})` : "") : "");
    }
    setLine(space!.line);
    if (space!.line || !notes.some((n) => n.source !== "said")) return;
    setDrafting(true);
    try {
      await saving.current;
      const got = (await api.boardLine(item.id, way)).line;
      setLine((now) => (now === "" ? got : now)); // 그사이 적었거나 돌아갔으면 그대로 둔다
    } catch {
      /* 초안이 없어도 직접 적을 수 있다 */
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

  const slot = (side: BoardSide, name: string, under: number | null = null) => (
    <Slot key={`${side}${under}`} name={name} notes={notes.filter((n) => n.side === side && n.under === under)} onAdd={(x) => add(x, side, under)} onEdit={edit} onDrop={drop} />
  );
  const choices = notes.filter((n) => n.side === "choice");

  return (
    <section>
      <div className="meet-now board">
        <div className="board-head">
          <p className="meet-badge">{t.name}</p>
          <button className="link small" disabled={helping} onClick={stuck}>
            {helping ? "생각하는 중…" : "막혔어요"}
          </button>
        </div>
        {way !== "ideas" || space.centre === item.text ? <h2>{item.text}</h2> : <p className="small muted">{item.text}</p>}
        {help?.kind === "ask" && (
          <p className="board-ask" role="status">
            {help.text}
          </p>
        )}
        {(way === "choose" || way === "talk") && item.quote && item.quote !== item.text && (
          <details className="meet-extra">
            <summary className="small">회의에서 나온 말</summary>
            <blockquote className="meet-quote small muted">
              {item.quote.split("\n").map((q, i) => (
                <p key={i}>{q}</p>
              ))}
            </blockquote>
          </details>
        )}

        {way === "choose" ? (
          <>
            <div className="board-grid">
              {choices.map((c) => (
                <div key={c.id} className={`board-col${pick === c.id ? " on" : ""}`}>
                  <button className="board-pick" aria-pressed={pick === c.id} onClick={() => (setPick(c.id), setLine(null))}>
                    <span aria-hidden="true">{pick === c.id ? "●" : "○"}</span>
                    {c.text}
                  </button>
                  {slot("good", "좋은 점", c.id)}
                  {slot("worry", "걱정되는 점", c.id)}
                </div>
              ))}
            </div>
            <Slot bare name="다른 답" notes={[]} onAdd={(x) => add(x, "choice")} onEdit={edit} onDrop={drop} />
          </>
        ) : way === "talk" ? (
          <div className="board-stack">{OPINION.map((o) => slot(o.side, o.name))}</div>
        ) : (
          <Map
            centre={space.centre}
            notes={notes}
            pick={pick}
            onPick={setPick}
            maybe={help?.kind === "idea" ? help : null}
            onMaybe={() => {
              add(help!.text, "", null, "ai");
              setHelp(null);
            }}
            placeholder={t.write}
            onAdd={(x) => add(x, "", pick)}
            onEdit={edit}
            onDrop={drop}
            top={
              way === "info" && (
                <p className="board-search">
                  {SEARCH.map((s) => (
                    <a key={s.name} className="link small" href={s.url + encodeURIComponent(item.text)} target="_blank" rel="noreferrer">
                      {s.name}에서 찾기
                    </a>
                  ))}
                </p>
              )
            }
          />
        )}

        {line === null ? (
          <button className="primary wide" disabled={way === "choose" && pick === null} onClick={wrap}>
            {way === "choose" && pick === null ? "답 하나를 눌러 고르세요" : "한 줄로 남기기"}
          </button>
        ) : (
          <form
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
      </div>
      {back}
    </section>
  );
}

/** 누르면 그 자리에서 고치거나 뺀다 */
function Fix({ was, onSave, onDrop, onClose }: { was: string; onSave: (t: string) => void; onDrop: () => void; onClose: () => void }) {
  const [text, setText] = useState(was);
  return (
    <form
      className="meet-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim()) onSave(text.trim());
        onClose();
      }}
    >
      <textarea rows={2} autoFocus maxLength={300} value={text} aria-label="고쳐 쓰기" onChange={(e) => setText(e.target.value)} />
      <div className="row">
        <button className="ghost">저장</button>
        <button type="button" className="link small" onClick={() => (onDrop(), onClose())}>
          빼기
        </button>
      </div>
    </form>
  );
}

/** 이름 붙은 칸 하나. 누르면 그 자리에 적는다 */
function Slot({ name, notes, bare, onAdd, onEdit, onDrop }: { name: string; notes: BoardNote[]; bare?: boolean; onAdd: (t: string) => void; onEdit: (id: number, t: string) => void; onDrop: (id: number) => void }) {
  const [text, setText] = useState<string | null>(null);
  const [fixing, setFixing] = useState<number | null>(null);
  return (
    <div className="board-slot">
      {!bare && <p className="small muted">{name}</p>}
      {notes.map((n) =>
        fixing === n.id ? (
          <Fix key={n.id} was={n.text} onSave={(x) => onEdit(n.id, x)} onDrop={() => onDrop(n.id)} onClose={() => setFixing(null)} />
        ) : (
          <button key={n.id} className="board-note" onClick={() => setFixing(n.id)}>
            {n.text}
          </button>
        ),
      )}
      {text === null ? (
        <button className="link small" aria-label={`${name} 적기`} onClick={() => setText("")}>
          + {bare ? name : "적기"}
        </button>
      ) : (
        <form
          className="meet-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) onAdd(text);
            setText(null);
          }}
        >
          <textarea rows={2} autoFocus maxLength={1000} value={text} aria-label={name} onChange={(e) => setText(e.target.value)} />
          <button className="ghost">{text.trim() ? "더하기" : "닫기"}</button>
        </form>
      )}
    </div>
  );
}

/** 안건이 가운데 놓인 마인드맵. 가지를 누르면 거기에 이어 적거나 고친다 */
function Map(p: {
  centre: string;
  notes: BoardNote[];
  pick: number | null;
  onPick: (id: number | null) => void;
  maybe: Stuck | null;
  onMaybe: () => void;
  placeholder: string;
  onAdd: (t: string) => void;
  onEdit: (id: number, t: string) => void;
  onDrop: (id: number) => void;
  top: ReactNode;
}) {
  const [text, setText] = useState("");
  const [fixing, setFixing] = useState(false);
  const [look, setLook] = useSaved<"map" | "list">("map-view", "map"); // 마인드맵 탭과 같이 쓴다
  const on = p.notes.find((n) => n.id === p.pick);
  const face = (n: BoardNote) => (
    <div className={`quick-branch board-node${n.id === p.pick ? " on" : ""}`}>
      <button aria-pressed={n.id === p.pick} onClick={() => (setFixing(false), p.onPick(n.id === p.pick ? null : n.id))}>
        {n.source === "said" && <span className="quick-angle">회의에서 나온 말</span>}
        {n.text}
      </button>
      {n.link && (
        <a href={n.link} target="_blank" rel="noreferrer" aria-label={`${host(n.link)} 열기`}>
          {host(n.link)} ↗
        </a>
      )}
    </div>
  );
  const maybe = p.maybe && (
    <button className="quick-branch maybe" onClick={p.onMaybe}>
      <span>
        <span className="quick-angle">AI · {p.maybe.angle}</span>
        {p.maybe.text}
      </span>
      <span className="quick-mark" aria-hidden="true">
        ＋
      </span>
    </button>
  );
  const nodes = [
    { id: "centre" as string | number, parent_id: null as string | number | null, text: p.centre, face: (<p className="quick-centre">{p.centre}</p>) as ReactNode },
    ...p.notes.map((n) => ({ id: n.id, parent_id: n.under ?? "centre", text: n.text, face: face(n) })),
    ...(maybe ? [{ id: "ai", parent_id: "centre", text: p.maybe!.text, face: maybe }] : []),
  ];
  const list = (under: number | null): ReactNode => {
    const cs = p.notes.filter((n) => n.under === under);
    return (
      (cs.length > 0 || (under === null && maybe)) && (
        <ul>
          {cs.map((n) => (
            <li key={n.id}>
              {face(n)}
              {list(n.id)}
            </li>
          ))}
          {under === null && maybe && <li>{maybe}</li>}
        </ul>
      )
    );
  };
  return (
    <>
      {p.top}
      {look === "map" ? (
        <SpreadMap inline nodes={nodes} node={(n) => n.face} onList={() => setLook("list")} />
      ) : (
        <div className="quick-map">
          <button className="link small" onClick={() => setLook("map")}>
            맵으로 보기
          </button>
          <p className="quick-centre">{p.centre}</p>
          {list(null)}
        </div>
      )}
      {on && fixing ? (
        <Fix key={on.id} was={on.text} onSave={(x) => p.onEdit(on.id, x)} onDrop={() => p.onDrop(on.id)} onClose={() => setFixing(false)} />
      ) : (
        <form
          className="meet-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (!text.trim()) return;
            p.onAdd(text);
            setText("");
          }}
        >
          {on && (
            <p className="board-on small">
              <span>“{on.text}”에 이어 적기</span>
              <button type="button" className="link small" onClick={() => setFixing(true)}>
                고치기
              </button>
            </p>
          )}
          <textarea rows={2} maxLength={3000} value={text} aria-label={p.placeholder} placeholder={p.placeholder} onChange={(e) => setText(e.target.value)} />
          {text.trim() && <button className="ghost">가지로 더하기</button>}
        </form>
      )}
    </>
  );
}
