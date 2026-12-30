import { useEffect, useState, type ReactNode } from "react";
import { api, ApiError } from "../api";
import { Choice, Focus, Loading } from "../components/Focus";
import { saveNow, useSaved } from "../resume";
import type { Idea, ItemKind, Leftovers, Meeting, MeetingItem, Todo } from "../types";

const STEPS = [
  { key: "before", label: "지난번" },
  { key: "check", label: "결론 확인" },
  { key: "assume", label: "가정" },
  { key: "open", label: "못 정한 것" },
  { key: "todo", label: "할 일" },
  { key: "sum", label: "정리" },
] as const;
type Step = (typeof STEPS)[number]["key"];

export const day = (iso: string) => {
  const [, m, d] = iso.split("-").map(Number);
  return `${m}월 ${d}일`;
};

/** 회의 하나: 결론 확인 → 가정 짚기 → 못 정한 것 풀기 → 할 일 → 한 장 정리. 어느 단계든 바로 갈 수 있다. */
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
  const [step, setStep] = useSaved<Step>(`meeting-${id}-step`, "check");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [removing, setRemoving] = useState(false);

  useEffect(() => {
    api.meeting(id).then(setM, (e) => setError(e instanceof ApiError ? e.message : "회의를 불러오지 못했어요."));
  }, [id]);

  /** 서버에 보내고 돌아온 회의로 화면을 바꾼다. 실패하면 false */
  async function run(send: () => Promise<Meeting | void>): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError("");
    try {
      const next = (await send()) ?? (await api.meeting(id));
      setM(next);
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했어요. 다시 해 주세요.");
      return false;
    } finally {
      setBusy(false);
    }
  }
  const go = (s: Step) => {
    setError("");
    setStep(s);
    window.scrollTo({ top: 0 });
  };

  const back = (
    <button className="link small" onClick={onBack}>
      회의 목록으로
    </button>
  );
  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );
  if (!m)
    return error ? (
      <Focus title="회의를 열 수 없어요" links={back}>
        {problem}
      </Focus>
    ) : (
      <Loading text="회의를 여는 중…" />
    );

  if (removing)
    return (
      <Focus
        title="이 회의를 지울까요?"
        sub="정한 것, 할 일, 회의로 만든 마인드맵이 함께 지워지고 되돌릴 수 없어요. 키우기로 보낸 생각은 남아요."
        links={
          <button className="link small" onClick={() => setRemoving(false)}>
            그대로 두기
          </button>
        }
      >
        <button
          className="primary wide"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              await api.deleteMeeting(id);
              saveNow(`meeting-${id}-step`, undefined);
              onBack();
            } catch (e) {
              setError(e instanceof ApiError ? e.message : "지우지 못했어요. 다시 해 주세요.");
              setBusy(false);
            }
          }}
        >
          지우기
        </button>
        {problem}
      </Focus>
    );

  const alive = (kind: ItemKind) => m.items.filter((i) => i.kind === kind && i.status !== "dropped");
  const props = { m, busy, run, go };
  const at: Step = step === "before" && !m.before ? "check" : step;

  return (
    <section>
      <nav className="meet-steps" aria-label="회의 정리 단계">
        {STEPS.filter((s) => s.key !== "before" || m.before).map((s) => (
          <button key={s.key} className={s.key === at ? "on" : ""} aria-current={s.key === at ? "step" : undefined} onClick={() => go(s.key)}>
            {s.label}
          </button>
        ))}
      </nav>
      {at === "before" && m.before && <Before {...props} before={m.before} problem={problem} />}
      {at === "check" && <Check {...props} alive={alive} problem={problem} />}
      {at === "assume" && <Assume {...props} items={alive("assumption")} problem={problem} />}
      {at === "open" && <Open {...props} items={[...alive("open"), ...alive("idea")]} onStart={onStart} problem={problem} />}
      {at === "todo" && <Todos {...props} found={alive("todo").filter((i) => i.status === "new" || i.status === "ok")} problem={problem} />}
      {at === "sum" && <Summary m={m} alive={alive} onNext={onNext} />}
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
    </section>
  );
}

interface StepProps {
  m: Meeting;
  busy: boolean;
  run: (send: () => Promise<Meeting | void>) => Promise<boolean>;
  go: (s: Step) => void;
  problem: ReactNode;
}

function Quote({ item }: { item: MeetingItem }) {
  if (!item.quote) return null;
  return (
    <details className="meet-quote">
      <summary className="small">회의에서 한 말</summary>
      {item.quote.split("\n").map((q, i) => (
        <p key={i} className="small muted">
          {q}
        </p>
      ))}
    </details>
  );
}

/** 직접 적기: 한 줄 + 버튼 */
function Add({ label, busy, onAdd }: { label: string; busy: boolean; onAdd: (text: string) => Promise<boolean> }) {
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
        더하기
      </button>
    </form>
  );
}

// ---------------- 0. 지난 회의에서 남은 것 ----------------
const ANSWER = { decided: "정했어요", open: "아직 못 정했어요", closed: "이제 필요 없어요" };

function Before({ m, busy, run, go, before, problem }: StepProps & { before: Leftovers }) {
  const [settling, setSettling] = useState<number | null>(null);
  const now = before.opens[0];
  const next = (
    <button className="primary wide" onClick={() => go("check")}>
      이번 회의로 넘어가기
    </button>
  );

  if (now && settling === now.item.id) {
    const found = m.items.filter((i) => i.kind === "decided" && i.status !== "dropped" && !i.from_item_id);
    const settle = async (b: { text?: string; match_id?: number }) => {
      const ok = await run(() => api.carry(m.id, { item_id: now.item.id, to: "decided", ...b }));
      if (ok) setSettling(null);
      return ok;
    };
    return (
      <Focus
        kicker={now.item.text}
        title="어떻게 정했나요?"
        sub={found.length ? "이번 회의에서 정한 것 중에 있으면 고르고, 없으면 적어 주세요." : undefined}
        links={
          <button className="link small" onClick={() => setSettling(null)}>
            뒤로
          </button>
        }
      >
        {found.map((i) => (
          <Choice key={i.id} onClick={() => settle({ match_id: i.id })}>
            {i.text}
          </Choice>
        ))}
        <Add label="정한 내용 직접 적기" busy={busy} onAdd={(text) => settle({ text })} />
        {problem}
      </Focus>
    );
  }

  const todos = before.todos.length > 0 && (
    <>
      <h3>지난번에 하기로 한 일</h3>
      <ul className="meet-todos">
        {before.todos.map(({ todo: t }) => (
          <li key={t.id}>
            <label className="check">
              <input type="checkbox" checked={!!t.done_at} disabled={busy} onChange={(e) => run(async () => void (await api.editTodo(t.id, { done: e.target.checked })))} />
              <span className={t.done_at ? "muted" : ""}>
                {t.text}
                <br />
                <span className="muted">{[t.who ?? "담당자 없음", t.due_on ? `${day(t.due_on)}까지` : "날짜 없음"].join(" · ")}</span>
              </span>
            </label>
          </li>
        ))}
      </ul>
    </>
  );
  const answered = before.answered.length > 0 && (
    <>
      <h3>답한 것</h3>
      <ul className="meet-todos">
        {before.answered.map((a) => (
          <li key={a.item_id}>
            <span className="small">
              {a.was}
              <br />
              <span className="muted">{a.result === "decided" ? `정했어요: ${a.text}` : ANSWER[a.result]}</span>
            </span>
            <button className="link small" disabled={busy} onClick={() => run(() => api.undoCarry(a.item_id))}>
              되돌리기
            </button>
          </li>
        ))}
      </ul>
    </>
  );

  if (!now)
    return (
      <Focus
        kicker={`지난 회의 · ${before.title} · ${day(before.held_on)}`}
        title={before.answered.length ? "지난번에 못 정한 것을 다 살펴봤어요" : "지난번에 못 정한 것은 없어요"}
        sub={before.todos.length ? "끝낸 일이 있으면 표시해 주세요. 안 끝난 일은 계속 남아 있어요." : undefined}
      >
        {todos}
        {answered}
        {problem}
        {next}
      </Focus>
    );
  return (
    <Focus
      kicker={`${now.meeting_title}에서 못 정한 것 · ${before.opens.length}개 남음`}
      title={now.item.text}
      sub="이번 회의에서 정해졌나요?"
      links={
        <button className="link small" onClick={() => go("check")}>
          나중에 볼래요
        </button>
      }
    >
      <Quote item={now.item} />
      <Choice hint="어떻게 정했는지 남겨요" onClick={() => setSettling(now.item.id)}>
        {ANSWER.decided}
      </Choice>
      <Choice hint={now.item.idea_id ? "키우던 생각도 이번 회의로 이어져요" : "이번 회의의 못 정한 것으로 넘겨요"} onClick={() => run(() => api.carry(m.id, { item_id: now.item.id, to: "open" }))}>
        {ANSWER.open}
      </Choice>
      <Choice onClick={() => run(() => api.carry(m.id, { item_id: now.item.id, to: "closed" }))}>{ANSWER.closed}</Choice>
      {problem}
      {todos}
      {answered}
    </Focus>
  );
}

// ---------------- 1. 결론 확인 ----------------
const GROUPS: { kind: ItemKind; name: string; add: string; move?: { to: ItemKind; label: string } }[] = [
  { kind: "decided", name: "정한 것", add: "빠진 결정 적기", move: { to: "open", label: "아직 못 정했어요" } },
  { kind: "open", name: "못 정한 것", add: "못 정한 것 적기", move: { to: "decided", label: "정했어요" } },
  { kind: "idea", name: "더 볼 아이디어", add: "아이디어 적기" },
];

function Check({ m, busy, run, go, alive, problem }: StepProps & { alive: (k: ItemKind) => MeetingItem[] }) {
  const [editing, setEditing] = useState<{ id: number; text: string } | null>(null);
  return (
    <Focus kicker={`${m.title} · ${day(m.held_on)}`} title="회의에서 이렇게 정한 게 맞나요?" sub="틀린 것만 고치면 돼요. 그대로 두면 맞는 것으로 볼게요.">
      {GROUPS.map((g) => (
        <div key={g.kind}>
          <h3>
            {g.name} {alive(g.kind).length}
          </h3>
          <ul className="cards meet-items">
            {alive(g.kind).map((i) => (
              <li key={i.id} className="card">
                {editing?.id === i.id ? (
                  <form
                    onSubmit={async (e) => {
                      e.preventDefault();
                      if (await run(() => api.editMeetingItem(i.id, { text: editing.text }))) setEditing(null);
                    }}
                  >
                    <textarea rows={2} autoFocus maxLength={500} value={editing.text} aria-label="고쳐 쓰기" onChange={(e) => setEditing({ id: i.id, text: e.target.value })} />
                    <div className="row">
                      <button className="ghost" disabled={busy || !editing.text.trim()}>
                        저장
                      </button>
                      <button type="button" className="link small" onClick={() => setEditing(null)}>
                        그만두기
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <p>{i.text}</p>
                    <Quote item={i} />
                    <div className="meet-acts">
                      <button className="link small" onClick={() => setEditing({ id: i.id, text: i.text })}>
                        고치기
                      </button>
                      {g.move && i.status !== "growing" && (
                        <button className="link small" disabled={busy} onClick={() => run(() => api.editMeetingItem(i.id, { kind: g.move!.to }))}>
                          {g.move.label}
                        </button>
                      )}
                      <button className="link small" disabled={busy} onClick={() => run(() => api.editMeetingItem(i.id, { status: "dropped" }))}>
                        빼기
                      </button>
                    </div>
                  </>
                )}
              </li>
            ))}
          </ul>
          <Add label={g.add} busy={busy} onAdd={(t) => run(() => api.addMeetingItem(m.id, g.kind, t))} />
        </div>
      ))}
      {problem}
      <button className="primary wide" disabled={busy} onClick={async () => (await run(() => api.confirmMeeting(m.id))) && go("assume")}>
        맞아요, 다음
      </button>
    </Focus>
  );
}

// ---------------- 2. 가정 짚기 ----------------
function Assume({ m, busy, run, go, items, problem }: StepProps & { items: MeetingItem[] }) {
  const now = items.find((i) => i.status === "new");
  const add = <Add label="확인 안 된 가정 직접 적기" busy={busy} onAdd={(t) => run(() => api.addMeetingItem(m.id, "assumption", t))} />;
  if (!now)
    return (
      <Focus title={items.length ? "가정을 다 살펴봤어요" : "근거 없이 넘어간 가정을 찾지 못했어요"} sub="회의에서 당연하게 여긴 것이 떠오르면 적어 주세요.">
        {items.map((i) => (
          <p key={i.id} className="small">
            {i.text} <span className="badge">{{ checked: "확인함", todo: "할 일로 남김", skipped: "넘어감" }[i.status as string] ?? ""}</span>{" "}
            {i.status !== "todo" && (
              <button className="link small" disabled={busy} onClick={() => run(() => api.editMeetingItem(i.id, { status: "new" }))}>
                다시 고르기
              </button>
            )}
          </p>
        ))}
        {add}
        {problem}
        <button className="primary wide" onClick={() => go("open")}>
          다음
        </button>
      </Focus>
    );
  return (
    <Focus
      kicker={`가정 ${items.indexOf(now) + 1}/${items.length}`}
      title={`"${now.text}"`}
      sub="회의에서 이렇게 보고 넘어갔어요. 확인해 본 적이 있나요?"
      links={
        <button className="link small" onClick={() => go("open")}>
          가정은 그만 볼래요
        </button>
      }
    >
      <Quote item={now} />
      <Choice onClick={() => run(() => api.editMeetingItem(now.id, { status: "checked" }))}>이미 확인했어요</Choice>
      <Choice hint="할 일에 넣어 둘게요" onClick={() => run(() => api.addTodo(m.id, { text: `확인하기: ${now.text}`, item_id: now.id }))}>
        확인해 볼래요
      </Choice>
      <Choice onClick={() => run(() => api.editMeetingItem(now.id, { status: "skipped" }))}>넘어갈래요</Choice>
      {problem}
    </Focus>
  );
}

// ---------------- 3. 못 정한 것 풀기 ----------------
function Open({ m, busy, run, go, items, onStart, problem }: StepProps & { items: MeetingItem[]; onStart: (idea: Idea) => void }) {
  const [picked, setPicked] = useState<number | null>(null);
  const [how, setHow] = useState<"problem" | "settle" | null>(null);
  const [text, setText] = useState("");
  const item = items.find((i) => i.id === picked);
  const close = () => {
    setPicked(null);
    setHow(null);
    setText("");
  };

  async function start(i: MeetingItem, to: "discover" | "develop") {
    let idea: Idea | null = null;
    await run(async () => {
      const r = await api.startMeetingItem(i.id, { to, hmw_text: to === "develop" ? text.trim() : undefined });
      // 이미 키우던 주제면 보던 자리에서 이어진다
      if (!i.idea_id) saveNow(`idea-${r.idea.id}-stage`, to === "develop" ? "grow" : "discover");
      if (r.definition_id) saveNow(`idea-${r.idea.id}-def`, r.definition_id);
      idea = r.idea;
    });
    if (idea) onStart(idea);
  }

  if (item && how === "problem")
    return (
      <Focus
        kicker={item.text}
        title="어떤 문제를 풀고 싶나요?"
        sub="누가, 어떤 때, 무엇이 불편한지 한 문장으로 적어요."
        links={
          <button className="link small" onClick={() => setHow(null)}>
            뒤로
          </button>
        }
      >
        <textarea rows={3} autoFocus maxLength={500} value={text} aria-label="풀고 싶은 문제" placeholder="어떻게 하면 …할 수 있을까?" onChange={(e) => setText(e.target.value)} />
        {problem}
        <button className="primary wide" disabled={busy || !text.trim()} onClick={() => start(item, "develop")}>
          해결책 만들러 가기
        </button>
      </Focus>
    );

  if (item && how === "settle")
    return (
      <Focus
        kicker={item.text}
        title="어떻게 정했나요?"
        links={
          <button className="link small" onClick={() => setHow(null)}>
            뒤로
          </button>
        }
      >
        <textarea rows={2} autoFocus maxLength={500} value={text} aria-label="정한 내용" placeholder="예: 홍보는 동아리 단톡방부터" onChange={(e) => setText(e.target.value)} />
        {problem}
        <button
          className="primary wide"
          disabled={busy || !text.trim()}
          onClick={async () => (await run(() => api.editMeetingItem(item.id, { kind: "decided", text: text.trim() }))) && close()}
        >
          정한 것으로 옮기기
        </button>
        <button
          className="ghost wide"
          disabled={busy}
          onClick={async () => (await run(() => api.addTodo(m.id, { text: `정하기: ${item.text}`, item_id: item.id }))) && close()}
        >
          나중에 정하게 할 일로 남기기
        </button>
      </Focus>
    );

  if (item)
    return (
      <Focus
        kicker={item.kind === "idea" ? "더 볼 아이디어" : "못 정한 것"}
        title={item.text}
        sub="지금 어디쯤에서 막혀 있나요?"
        links={
          <button className="link small" onClick={close}>
            목록으로
          </button>
        }
      >
        <Quote item={item} />
        <Choice hint="문제 찾기부터 차근차근 가요" onClick={() => start(item, "discover")}>
          무엇이 문제인지 흐려요
        </Choice>
        <Choice hint="풀 문제를 한 문장으로 적고 해결책을 떠올려요" onClick={() => setHow("problem")}>
          문제는 알겠는데 방법이 없어요
        </Choice>
        <Choice hint="여기서 정하거나 할 일로 남겨요" onClick={() => setHow("settle")}>
          고르기만 하면 돼요
        </Choice>
        <Choice onClick={async () => (await run(() => api.editMeetingItem(item.id, { status: "skipped" }))) && close()}>나중에 볼래요</Choice>
        {problem}
      </Focus>
    );

  const state = { growing: "키우는 중", todo: "할 일로 남김", skipped: "나중에", settled: "다음 회의에서 정함", carried: "다음 회의로 넘김", closed: "필요 없어짐" } as Record<string, string>;
  return (
    <Focus title={items.length ? "못 정한 것을 하나씩 풀어 봐요" : "못 정한 것이 없어요"} sub={items.length ? "지금 풀고 싶은 것만 골라도 돼요." : undefined}>
      {items.map((i) => (
        <Choice
          key={i.id}
          hint={[i.kind === "idea" && "더 볼 아이디어", state[i.status]].filter(Boolean).join(" · ") || undefined}
          onClick={() => (i.idea_id ? start(i, "discover") : setPicked(i.id))}
        >
          {i.text}
        </Choice>
      ))}
      <Add label="못 정한 것 적기" busy={busy} onAdd={(t) => run(() => api.addMeetingItem(m.id, "open", t))} />
      {problem}
      <button className="primary wide" onClick={() => go("todo")}>
        할 일로 넘어가기
      </button>
    </Focus>
  );
}

// ---------------- 4. 할 일 ----------------
function TodoFields({
  people,
  who,
  due,
  onWho,
  onDue,
}: {
  people: string[];
  who: string;
  due: string;
  onWho: (v: string) => void;
  onDue: (v: string) => void;
}) {
  return (
    <>
      <div className="meet-who">
        {people.map((p) => (
          <button key={p} type="button" className={`meet-chip${who === p ? " on" : ""}`} aria-pressed={who === p} onClick={() => onWho(who === p ? "" : p)}>
            {p}
          </button>
        ))}
        <input value={people.includes(who) ? "" : who} maxLength={40} aria-label="담당자 직접 적기" placeholder="담당자" onChange={(e) => onWho(e.target.value)} />
      </div>
      <label className="meet-date">
        <span>언제까지</span>
        <input type="date" value={due} onChange={(e) => onDue(e.target.value)} />
      </label>
    </>
  );
}

function TodoForm({
  people,
  item,
  todo,
  busy,
  button,
  onSave,
  extra,
}: {
  people: string[];
  item?: MeetingItem;
  todo?: Todo;
  busy: boolean;
  button: string;
  onSave: (b: { text: string; who: string | null; due_on: string | null }) => Promise<boolean>;
  extra?: ReactNode;
}) {
  const from = todo ?? item;
  const [text, setText] = useState(from?.text ?? "");
  const [who, setWho] = useState(from?.who ?? "");
  const [due, setDue] = useState(from?.due_on ?? "");
  return (
    <form
      className="meet-form"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!text.trim()) return;
        if ((await onSave({ text: text.trim(), who: who.trim() || null, due_on: due || null })) && !from) {
          setText("");
          setWho("");
          setDue("");
        }
      }}
    >
      <input value={text} maxLength={500} aria-label="할 일" placeholder="할 일 직접 적기" onChange={(e) => setText(e.target.value)} />
      {(from || text.trim()) && <TodoFields people={people} who={who} due={due} onWho={setWho} onDue={setDue} />}
      <div className="row">
        <button className="ghost" disabled={busy || !text.trim()}>
          {button}
        </button>
        {extra}
      </div>
    </form>
  );
}

function Todos({ m, busy, run, go, found, problem }: StepProps & { found: MeetingItem[] }) {
  const [editing, setEditing] = useState<number | null>(null);
  return (
    <Focus title="다음까지 누가 무엇을 할까요?" sub={found.length ? "회의에서 나온 할 일이에요. 빈칸만 채워 넣어 주세요." : undefined}>
      {found.map((i) => (
        <div key={i.id} className="card">
          <Quote item={i} />
          <TodoForm
            people={m.people}
            item={i}
            busy={busy}
            button="할 일에 넣기"
            onSave={(b) => run(() => api.addTodo(m.id, { ...b, item_id: i.id }))}
            extra={
              <button type="button" className="link small" disabled={busy} onClick={() => run(() => api.editMeetingItem(i.id, { status: "dropped" }))}>
                빼기
              </button>
            }
          />
        </div>
      ))}
      <h3>할 일 {m.todos.length}</h3>
      {m.todos.length > 0 && (
        <ul className="meet-todos">
          {m.todos.map((t) =>
            editing === t.id ? (
              <li key={t.id}>
                <TodoForm
                  people={m.people}
                  todo={t}
                  busy={busy}
                  button="저장"
                  onSave={async (b) => {
                    const ok = await run(async () => void (await api.editTodo(t.id, b)));
                    if (ok) setEditing(null);
                    return ok;
                  }}
                  extra={
                    <button type="button" className="link small" disabled={busy} onClick={() => run(() => api.deleteTodo(t.id))}>
                      지우기
                    </button>
                  }
                />
              </li>
            ) : (
              <li key={t.id}>
                <label className="check">
                  <input type="checkbox" checked={!!t.done_at} disabled={busy} onChange={(e) => run(async () => void (await api.editTodo(t.id, { done: e.target.checked })))} />
                  <span className={t.done_at ? "muted" : ""}>
                    {t.text}
                    <br />
                    <span className="muted">{[t.who ?? "담당자 없음", t.due_on ? `${day(t.due_on)}까지` : "날짜 없음"].join(" · ")}</span>
                  </span>
                </label>
                <button className="link small" onClick={() => setEditing(t.id)}>
                  고치기
                </button>
              </li>
            ),
          )}
        </ul>
      )}
      <TodoForm people={m.people} busy={busy} button="더하기" onSave={(b) => run(() => api.addTodo(m.id, b))} />
      {problem}
      <button className="primary wide" onClick={() => go("sum")}>
        한 장으로 보기
      </button>
    </Focus>
  );
}

// ---------------- 5. 한 장 정리 ----------------
function Summary({ m, alive, onNext }: { m: Meeting; alive: (k: ItemKind) => MeetingItem[]; onNext: () => void }) {
  const [copied, setCopied] = useState<"ok" | "fail" | null>(null);
  const unsure = [...alive("decided"), ...alive("open")].some((i) => i.status === "new");
  const line = (t: Todo) => [t.text, t.who, t.due_on && `${day(t.due_on)}까지`, t.done_at && "끝냄"].filter(Boolean).join(" · ");
  const late = (m.before?.todos ?? []).map((x) => x.todo).filter((t) => !t.done_at);
  const parts = [
    { name: "정한 것", lines: alive("decided").map((i) => i.text) },
    { name: "못 정한 것", lines: alive("open").map((i) => i.text) },
    { name: "할 일", lines: m.todos.map(line) },
    ...(late.length ? [{ name: "지난번부터 남은 할 일", lines: late.map(line) }] : []),
  ];
  const text = [`${m.title} (${day(m.held_on)})`, ...parts.map((p) => `[${p.name}]\n${p.lines.map((l) => `- ${l}`).join("\n") || "- 없음"}`)].join("\n\n");
  return (
    <Focus kicker={day(m.held_on)} title={m.title} sub={unsure ? "아직 결론 확인을 마치지 않은 내용이 들어 있어요." : undefined}>
      {parts.map((p) => (
        <div key={p.name}>
          <h3>{p.name}</h3>
          {p.lines.length ? (
            <ul className="meet-sum">
              {p.lines.map((l, i) => (
                <li key={i}>{l}</li>
              ))}
            </ul>
          ) : (
            <p className="small muted">없음</p>
          )}
        </div>
      ))}
      <button
        className="primary wide"
        onClick={() =>
          (navigator.clipboard?.writeText(text) ?? Promise.reject()).then(
            () => setCopied("ok"),
            () => setCopied("fail"),
          )
        }
      >
        글로 복사하기
      </button>
      {copied && (
        <p className="small muted" role="status">
          {copied === "ok" ? "복사했어요. 단톡방에 붙여 넣으면 돼요." : "복사하지 못했어요. 글을 길게 눌러 직접 복사해 주세요."}
        </p>
      )}
      <button className="ghost wide" onClick={onNext}>
        이 회의에 이어서 다음 회의 하기
      </button>
    </Focus>
  );
}
