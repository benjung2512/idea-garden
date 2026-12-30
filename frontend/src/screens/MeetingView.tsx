import { useEffect, useState, type ReactNode } from "react";
import { api, ApiError } from "../api";
import { Focus, Loading } from "../components/Focus";
import { saveNow } from "../resume";
import type { Idea, ItemKind, ItemOption, Leftovers, Meeting, MeetingItem, Todo } from "../types";

export const day = (iso: string) => {
  const [, m, d] = iso.split("-").map(Number);
  return `${m}월 ${d}일`;
};

const todoLine = (t: Todo) => [t.text, t.who, t.due_on && `${day(t.due_on)}까지`, t.done_at && "끝냄"].filter(Boolean).join(" · ");

/** 회의 하나를 한 화면에서 본다. 넘어가는 단계는 없고, 줄을 누르면 그 자리에서 고친다. */
export default function MeetingView({
  id,
  onBack,
  onNext,
  onStart,
  onMap,
}: {
  id: number;
  onBack: () => void;
  onNext: () => void;
  onStart: (idea: Idea) => void;
  onMap: (mapId: number) => void;
}) {
  const [m, setM] = useState<Meeting | null>(null);
  const [open, setOpen] = useState<string | null>(null); // 펼친 줄은 하나만
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [asking, setAsking] = useState<Record<number, string>>({}); // 추천: "wait"이면 받는 중, 아니면 실패한 이유
  const [copied, setCopied] = useState(false);
  const [removing, setRemoving] = useState(false);

  useEffect(() => {
    api.meeting(id).then(setM, (e) => setError(e instanceof ApiError ? e.message : "회의를 불러오지 못했어요."));
  }, [id]);

  /** 서버에 보내고 돌아온 회의로 화면을 바꾼다. 되면 펼친 줄을 접는다. 실패하면 false */
  async function run(send: () => Promise<Meeting | void>): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError("");
    try {
      setM((await send()) ?? (await api.meeting(id)));
      setOpen(null);
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했어요. 다시 해 주세요.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  /** 추천 3개 받기. 줄을 접거나 다른 일을 해도 그 항목에만 붙는다 */
  async function suggest(i: MeetingItem, more = false) {
    if (asking[i.id] === "wait") return;
    setAsking((a) => ({ ...a, [i.id]: "wait" }));
    try {
      const options = await api.suggestOptions(i.id, more);
      setM((now) => now && { ...now, items: now.items.map((x) => (x.id === i.id ? { ...x, options } : x)) });
      setAsking(({ [i.id]: _, ...rest }) => rest);
    } catch (e) {
      setAsking((a) => ({ ...a, [i.id]: e instanceof ApiError ? e.message : "연결이 끊겼어요. 잠시 뒤 다시 해 주세요." }));
    }
  }

  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );
  const back = (
    <button className="link small" onClick={onBack}>
      회의 목록으로
    </button>
  );
  if (!m)
    return error ? (
      <Focus title="회의를 열 수 없어요" links={back}>
        {problem}
      </Focus>
    ) : (
      <Loading text="회의를 여는 중…" />
    );

  async function start(i: MeetingItem, to: "discover" | "develop") {
    let idea: Idea | null = null;
    await run(async () => {
      const r = await api.startMeetingItem(i.id, { to, hmw_text: to === "develop" ? i.text : undefined });
      // 이미 키우던 주제면 보던 자리에서 이어진다
      if (!i.idea_id) saveNow(`idea-${r.idea.id}-stage`, to === "develop" ? "grow" : "discover");
      if (r.definition_id) saveNow(`idea-${r.idea.id}-def`, r.definition_id);
      idea = r.idea;
    });
    if (idea) onStart(idea);
  }

  const alive = (kind: ItemKind) => m.items.filter((i) => i.kind === kind && i.status !== "dropped");
  const withAi = m.items.some((i) => i.source === "ai"); // AI 없이 넣은 회의는 누를 때만 보낸다
  const undecided = (i: MeetingItem) => ["new", "ok", "skipped"].includes(i.status);
  const opens = [...alive("open"), ...alive("idea")];
  const assumptions = alive("assumption");
  const decided = alive("decided");
  const late = (m.before?.todos ?? []).map((x) => x.todo).filter((t) => !t.done_at);
  const row = (key: string) => ({ on: open === key, onToggle: () => (setError(""), setOpen(open === key ? null : key)), problem });
  const add = (kind: ItemKind, label: string) => (
    <More {...row(`add-${kind}`)}>
      <Add label={label} busy={busy} onAdd={(t) => run(() => api.addMeetingItem(m.id, kind, t))} />
    </More>
  );
  const itemEdit = (i: MeetingItem) => (
    <Edit text={i.text} busy={busy} onSave={(text) => run(() => api.editMeetingItem(i.id, { text }))} onDrop={() => run(() => api.editMeetingItem(i.id, { status: "dropped" }))} />
  );

  const parts = [
    { name: "정한 것", lines: decided.map((i) => i.text) },
    { name: "못 정한 것", lines: alive("open").map((i) => i.text) },
    { name: "할 일", lines: m.todos.map(todoLine) },
    ...(late.length ? [{ name: "지난번부터 남은 할 일", lines: late.map(todoLine) }] : []),
  ];
  const text = [`${m.title} (${day(m.held_on)})`, ...parts.map((p) => `[${p.name}]\n${p.lines.map((l) => `- ${l}`).join("\n") || "- 없음"}`)].join("\n\n");
  const state = { growing: "키우는 중", todo: "할 일로 남김", settled: "다음 회의에서 정함", carried: "다음 회의로 넘김", closed: "필요 없어짐" } as Record<string, string>;

  return (
    <section>
      <Focus kicker={day(m.held_on)} title={m.title} sub="틀린 것이나 풀고 싶은 것만 눌러 주세요.">
        {m.before && <Before m={m} before={m.before} busy={busy} run={run} row={row} />}

        <h3>못 정한 것 {opens.length}</h3>
        <ul className="meet-rows">
          {opens.map((i) => (
            <Row
              key={i.id}
              {...row(`i${i.id}`)}
              onToggle={() => {
                row(`i${i.id}`).onToggle();
                if (open !== `i${i.id}` && withAi && undecided(i) && !i.options.length) suggest(i);
              }}
              text={i.text}
              hint={[i.kind === "idea" && "더 볼 아이디어", state[i.status]].filter(Boolean).join(" · ")}
            >
              <Quote item={i} />
              {undecided(i) && (
                <Options
                  item={i}
                  busy={busy}
                  asking={asking[i.id]}
                  onAsk={() => suggest(i, i.options.length > 0)}
                  onPick={(o) => run(() => (o.kind === "decide" ? api.editMeetingItem(i.id, { kind: "decided", text: o.text }) : api.addTodo(m.id, { text: o.text, item_id: i.id })))}
                />
              )}
              <Add label="직접 적기" button="정했어요" busy={busy} onAdd={(t) => run(() => api.editMeetingItem(i.id, { kind: "decided", text: t }))} />
              <div className="meet-acts">
                {i.idea_id ? (
                  <button className="link small" disabled={busy} onClick={() => start(i, "discover")}>
                    이어서 키우기
                  </button>
                ) : (
                  <>
                    {i.status !== "todo" && (
                      <button className="link small" disabled={busy} onClick={() => run(() => api.addTodo(m.id, { text: `정하기: ${i.text}`, item_id: i.id }))}>
                        나중에 정하기
                      </button>
                    )}
                    <button className="link small" disabled={busy} onClick={() => start(i, "discover")}>
                      문제부터 깊이 풀기
                    </button>
                    <button className="link small" disabled={busy} onClick={() => start(i, "develop")}>
                      해결책 넓혀 보기
                    </button>
                  </>
                )}
              </div>
              {itemEdit(i)}
            </Row>
          ))}
        </ul>
        {add("open", "못 정한 것 적기")}

        {assumptions.length > 0 && (
          <>
            <h3>확인 안 하고 넘어간 것 {assumptions.length}</h3>
            <ul className="meet-rows">
              {assumptions.map((i) => (
                <Row key={i.id} {...row(`i${i.id}`)} text={i.text} hint={{ checked: "확인함", todo: "할 일로 남김" }[i.status as string]}>
                  <Quote item={i} />
                  <div className="meet-pick">
                    <button className="ghost" disabled={busy} onClick={() => run(() => api.editMeetingItem(i.id, { status: "checked" }))}>
                      이미 확인했어요
                    </button>
                    {i.status !== "todo" && (
                      <button className="ghost" disabled={busy} onClick={() => run(() => api.addTodo(m.id, { text: `확인하기: ${i.text}`, item_id: i.id }))}>
                        확인을 할 일로
                      </button>
                    )}
                  </div>
                  {itemEdit(i)}
                </Row>
              ))}
            </ul>
          </>
        )}

        <h3>할 일 {m.todos.length}</h3>
        <ul className="meet-rows">
          {m.todos.map((t) => (
            <TodoRow key={t.id} t={t} busy={busy} run={run} row={row(`t${t.id}`)}>
              <Quote item={m.items.find((i) => i.id === t.item_id)} />
              <TodoForm people={m.people} todo={t} busy={busy} onSave={(b) => run(async () => void (await api.editTodo(t.id, b)))} onDrop={() => run(() => api.deleteTodo(t.id))} />
            </TodoRow>
          ))}
        </ul>
        <More {...row("add-todo")}>
          <TodoForm people={m.people} busy={busy} onSave={(b) => run(() => api.addTodo(m.id, b))} />
        </More>

        <h3>정한 것 {decided.length}</h3>
        <ul className="meet-rows">
          {decided.map((i) => (
            <Row key={i.id} {...row(`i${i.id}`)} text={i.text} hint={i.asked && i.asked !== i.text ? `못 정했던 것: ${i.asked}` : undefined}>
              <Quote item={i} />
              <div className="meet-pick">
                <button className="ghost" disabled={busy} onClick={() => run(() => api.editMeetingItem(i.id, { kind: "open" }))}>
                  아직 못 정했어요
                </button>
              </div>
              {itemEdit(i)}
            </Row>
          ))}
        </ul>
        {add("decided", "빠진 결정 적기")}

        {open === null && problem}
        <button
          className="primary wide"
          onClick={() =>
            (navigator.clipboard?.writeText(text) ?? Promise.reject()).then(
              () => setCopied(true),
              () => setError("복사하지 못했어요. 글을 길게 눌러 직접 복사해 주세요."),
            )
          }
        >
          {copied ? "복사했어요. 단톡방에 붙여 넣으세요" : "정리한 글 복사하기"}
        </button>
        <button className="ghost wide" onClick={onNext}>
          이 회의에 이어서 다음 회의 하기
        </button>
      </Focus>
      {removing ? (
        <div className="card">
          <p>정한 것, 할 일, 회의로 만든 마인드맵이 함께 지워지고 되돌릴 수 없어요. 키우기로 보낸 생각은 남아요.</p>
          <div className="row">
            <button
              className="ghost"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  await api.deleteMeeting(id);
                  onBack();
                } catch (e) {
                  setError(e instanceof ApiError ? e.message : "지우지 못했어요. 다시 해 주세요.");
                  setBusy(false);
                }
              }}
            >
              지우기
            </button>
            <button className="link small" onClick={() => setRemoving(false)}>
              그대로 두기
            </button>
          </div>
        </div>
      ) : (
        <div className="focus-links">
          {back}
          {m.mindmap_id && (
            <button className="link small" onClick={() => onMap(m.mindmap_id!)}>
              마인드맵 보기
            </button>
          )}
          <button className="link small" onClick={() => setRemoving(true)}>
            회의 지우기
          </button>
        </div>
      )}
    </section>
  );
}

type Run = (send: () => Promise<Meeting | void>) => Promise<boolean>;
interface RowState {
  on: boolean;
  onToggle: () => void;
  problem: ReactNode;
}

/** 한 줄. 누르면 할 수 있는 일이 그 아래에 펼쳐진다. */
function Row({ text, hint, lead, on, onToggle, problem, children }: RowState & { text: string; hint?: string | false; lead?: ReactNode; children: ReactNode }) {
  return (
    <li className={on ? "on" : ""}>
      <div className="meet-line">
        {lead}
        <button className="meet-open" aria-expanded={on} onClick={onToggle}>
          <span>
            {text}
            {hint && <span className="small muted">{hint}</span>}
          </span>
        </button>
      </div>
      {on && (
        <div className="meet-body">
          {children}
          {problem}
        </div>
      )}
    </li>
  );
}

function TodoRow({ t, busy, run, row, children }: { t: Todo; busy: boolean; run: Run; row: RowState; children: ReactNode }) {
  return (
    <Row
      {...row}
      text={t.text}
      hint={[t.who ?? "담당자 없음", t.due_on ? `${day(t.due_on)}까지` : "날짜 없음", t.done_at && "끝냄"].filter(Boolean).join(" · ")}
      lead={
        <label className="meet-tick">
          <input type="checkbox" aria-label={`끝냄: ${t.text}`} checked={!!t.done_at} disabled={busy} onChange={(e) => run(async () => void (await api.editTodo(t.id, { done: e.target.checked })))} />
        </label>
      }
    >
      {children}
    </Row>
  );
}

function More({ on, onToggle, problem, children }: RowState & { children: ReactNode }) {
  if (!on)
    return (
      <button className="link small" onClick={onToggle}>
        + 더하기
      </button>
    );
  return (
    <div>
      {children}
      {problem}
    </div>
  );
}

function Quote({ item }: { item?: MeetingItem }) {
  if (!item?.quote) return null;
  return (
    <blockquote className="meet-quote small muted" aria-label="회의에서 한 말">
      {item.quote.split("\n").map((q, i) => (
        <p key={i}>{q}</p>
      ))}
    </blockquote>
  );
}

/** 못 정한 것에 AI가 낸 추천. 고르면 정한 것이나 할 일이 된다. */
function Options({ item, busy, asking, onAsk, onPick }: { item: MeetingItem; busy: boolean; asking?: string; onAsk: () => void; onPick: (o: ItemOption) => void }) {
  if (asking === "wait")
    return (
      <p className="small muted" role="status">
        고를 만한 답을 찾는 중이에요…
      </p>
    );
  return (
    <div className="meet-options">
      {item.options.length > 0 && <p className="small muted">AI가 낸 추천이에요. 회의에서 나온 말은 아니에요.</p>}
      {item.options.map((o) => (
        <button key={o.text} className="choice" disabled={busy} onClick={() => onPick(o)}>
          <span>{o.text}</span>
          <span className="choice-hint">
            {o.kind === "do" ? "할 일로" : "이걸로 정하기"}
            {o.why && ` · ${o.why}`}
          </span>
        </button>
      ))}
      {asking && (
        <p className="error" role="alert">
          {asking}
        </p>
      )}
      <button className="link small" disabled={busy} onClick={onAsk}>
        {item.options.length ? "다른 추천 보기" : "AI 추천 받기"}
      </button>
    </div>
  );
}

/** 직접 적기: 한 줄 + 버튼 */
function Add({ label, button = "더하기", busy, onAdd }: { label: string; button?: string; busy: boolean; onAdd: (text: string) => Promise<boolean> }) {
  const [text, setText] = useState("");
  return (
    <form
      className="row"
      onSubmit={async (e) => {
        e.preventDefault();
        if (text.trim() && (await onAdd(text.trim()))) setText("");
      }}
    >
      <input value={text} maxLength={500} aria-label={label} placeholder={label} onChange={(e) => setText(e.target.value)} />
      <button className="ghost" disabled={busy || !text.trim()}>
        {button}
      </button>
    </form>
  );
}

/** 고치기·빼기 */
function Edit({ text: was, busy, onSave, onDrop }: { text: string; busy: boolean; onSave: (t: string) => Promise<boolean>; onDrop: () => void }) {
  const [text, setText] = useState<string | null>(null);
  if (text === null)
    return (
      <div className="meet-acts">
        <button className="link small" onClick={() => setText(was)}>
          고치기
        </button>
        <button className="link small" disabled={busy} onClick={onDrop}>
          빼기
        </button>
      </div>
    );
  return (
    <form
      className="meet-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim()) onSave(text.trim());
      }}
    >
      <textarea rows={2} autoFocus maxLength={500} value={text} aria-label="고쳐 쓰기" onChange={(e) => setText(e.target.value)} />
      <div className="row">
        <button className="ghost" disabled={busy || !text.trim()}>
          저장
        </button>
        <button type="button" className="link small" onClick={() => setText(null)}>
          그만두기
        </button>
      </div>
    </form>
  );
}

// ---------------- 지난 회의에서 남은 것 ----------------
function Before({ m, before, busy, run, row }: { m: Meeting; before: Leftovers; busy: boolean; run: Run; row: (key: string) => RowState }) {
  const found = m.items.filter((i) => i.kind === "decided" && i.status !== "dropped" && !i.from_item_id);
  if (!before.opens.length && !before.todos.length && !before.answered.length) return null;
  return (
    <>
      <h3>지난번에 남은 것 {before.opens.length + before.todos.filter((x) => !x.todo.done_at).length}</h3>
      <ul className="meet-rows">
        {before.opens.map(({ item: i }) => (
          <Row key={i.id} {...row(`b${i.id}`)} text={i.text} hint="이번에 정해졌나요?">
            {found.length > 0 && <p className="small muted">이번에 정한 것 중에 있으면 고르세요</p>}
            <div className="meet-pick">
              {found.map((f) => (
                <button key={f.id} className="ghost" disabled={busy} onClick={() => run(() => api.carry(m.id, { item_id: i.id, to: "decided", match_id: f.id }))}>
                  {f.text}
                </button>
              ))}
            </div>
            <Add label="정한 내용 직접 적기" button="정했어요" busy={busy} onAdd={(text) => run(() => api.carry(m.id, { item_id: i.id, to: "decided", text }))} />
            <div className="meet-pick">
              <button className="ghost" disabled={busy} onClick={() => run(() => api.carry(m.id, { item_id: i.id, to: "open" }))}>
                아직 못 정했어요
              </button>
              <button className="ghost" disabled={busy} onClick={() => run(() => api.carry(m.id, { item_id: i.id, to: "closed" }))}>
                이제 필요 없어요
              </button>
            </div>
          </Row>
        ))}
        {before.todos.map(({ todo: t }) => (
          <TodoRow key={t.id} t={t} busy={busy} run={run} row={row(`t${t.id}`)}>
            <TodoForm people={m.people} todo={t} busy={busy} onSave={(b) => run(async () => void (await api.editTodo(t.id, b)))} onDrop={() => run(() => api.deleteTodo(t.id))} />
          </TodoRow>
        ))}
      </ul>
      {before.answered.length > 0 && (
        <details className="meet-answered">
          <summary className="small">답한 것 {before.answered.length}</summary>
          {before.answered.map((a) => (
            <p key={a.item_id} className="small">
              {a.was} <span className="muted">{{ decided: `정함: ${a.text}`, open: "이번 회의로 넘김", closed: "필요 없어짐" }[a.result]}</span>{" "}
              <button className="link small" disabled={busy} onClick={() => run(() => api.undoCarry(a.item_id))}>
                되돌리기
              </button>
            </p>
          ))}
        </details>
      )}
    </>
  );
}

// ---------------- 할 일 ----------------
function TodoForm({
  people,
  todo,
  busy,
  onSave,
  onDrop,
}: {
  people: string[];
  todo?: Todo;
  busy: boolean;
  onSave: (b: { text: string; who: string | null; due_on: string | null }) => Promise<boolean>;
  onDrop?: () => void;
}) {
  const [text, setText] = useState(todo?.text ?? "");
  const [who, setWho] = useState(todo?.who ?? "");
  const [due, setDue] = useState(todo?.due_on ?? "");
  return (
    <form
      className="meet-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim()) onSave({ text: text.trim(), who: who.trim() || null, due_on: due || null });
      }}
    >
      <input value={text} maxLength={500} aria-label="할 일" placeholder="할 일 적기" onChange={(e) => setText(e.target.value)} />
      <div className="meet-who">
        {people.map((p) => (
          <button key={p} type="button" className={`meet-chip${who === p ? " on" : ""}`} aria-pressed={who === p} onClick={() => setWho(who === p ? "" : p)}>
            {p}
          </button>
        ))}
        <input value={people.includes(who) ? "" : who} maxLength={40} aria-label="담당자 직접 적기" placeholder="담당자" onChange={(e) => setWho(e.target.value)} />
      </div>
      <label className="meet-date">
        <span>언제까지</span>
        <input type="date" value={due} onChange={(e) => setDue(e.target.value)} />
      </label>
      <div className="row">
        <button className="ghost" disabled={busy || !text.trim()}>
          저장
        </button>
        {onDrop && (
          <button type="button" className="link small" disabled={busy} onClick={onDrop}>
            지우기
          </button>
        )}
      </div>
    </form>
  );
}
