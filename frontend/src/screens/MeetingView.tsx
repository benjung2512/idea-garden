import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError } from "../api";
import Board, { boardAct, endOf } from "./Board";
import { Focus, Loading } from "../components/Focus";
import TrialLink from "../components/TrialLink";
import { loadSaved, saveNow, useSaved } from "../resume";
import type { Idea, ItemKind, BoardWay, ItemWay, Leftovers, Meeting, MeetingItem, Todo } from "../types";

export const day = (iso: string) => {
  const [, m, d] = iso.split("-").map(Number);
  return `${m}월 ${d}일`;
};

/** 못 정한 것의 유형 이름. 버튼과 화면 글은 Board.tsx의 SPACE에 있다 */
const FIND = "문제부터 찾기";
const WAYS: Record<ItemWay, string> = {
  problem: "무엇이 문제인지 흐려요",
  ideas: "아이디어가 필요해요",
  choose: "답은 나왔는데 못 골랐어요",
  think: "생각 정리가 먼저예요",
  info: "알아봐야 정할 수 있어요",
  talk: "의견이 부딪혀요",
};

const wayOf = (i: MeetingItem): ItemWay => i.route?.way ?? "think";
/** "다른 방법으로"를 누르면 갈 유형 */
const otherOf = (i: MeetingItem): ItemWay => i.route?.second || (wayOf(i) === "think" ? "ideas" : "think");
const todoLine = (t: Todo) => [t.text, t.who, t.due_on && `${day(t.due_on)}까지`, t.done_at && "끝냄"].filter(Boolean).join(" · ");

/** 회의 하나를 한 화면에서 본다. 넘어가는 단계는 없고, 줄을 누르면 그 자리에서 고친다. */
export default function MeetingView({
  id,
  onBack,
  onOpen,
  onNext,
  onStart,
  onMap,
}: {
  id: number;
  onBack: () => void;
  onOpen: (id: number) => void;
  onNext: () => void;
  onStart: (idea: Idea) => void;
  onMap: (mapId: number) => void;
}) {
  const [m, setM] = useState<Meeting | null>(null);
  const [open, setOpen] = useState<string | null>(null); // 펼친 줄은 하나만
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [undo, setUndo] = useState<{ done: string; back: () => Promise<Meeting | void>; made?: number } | null>(null); // 방금 치운 안건. made는 방금 정한 것

  const [later, setLater] = useSaved<number[]>(`meeting-${id}-later`, []); // 지난번에 남은 것 가운데 넘어간 것
  // AI가 뒤에서 읽는 동안 다 됐는지 묻는다
  useEffect(() => {
    let timer: number | undefined;
    let gone = false;
    const ask = (wait: number) =>
      api.meeting(id).then(
        (x) => {
          if (gone) return;
          setM(x);
          if (x.state === "reading") timer = window.setTimeout(() => ask(1500), 1500);
          else if (x.state === "ready") saveNow(`meeting-${id}-text`, undefined); // 다시 읽을 일이 없으니 이 기기에서도 지운다
        },
        (e) => {
          if (gone) return;
          // 폰이 잠깐 끊긴 것은 넘기고 다시 묻는다
          if (e instanceof ApiError || wait > 20000) setError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 다시 열어 주세요.");
          else timer = window.setTimeout(() => ask(wait * 2), wait);
        },
      );
    ask(1500);
    return () => {
      gone = true;
      window.clearTimeout(timer);
    };
  }, [id]);

  // 예전에 정리했거나 직접 적은 안건은 열 때 한 번에 판단한다
  const [board, setBoard] = useSaved<{ item: number; way: BoardWay } | null>(`meeting-${id}-board`, null); // 찾으러 나갔다 와도 펼치던 안건으로 돌아온다
  useEffect(() => {
    saveNow("board-open", board ? id : undefined);
    return () => saveNow("board-open", undefined);
  }, [id, !board]); // eslint-disable-line react-hooks/exhaustive-deps
  const [judging, setJudging] = useState<number[]>([]);
  const tried = useRef("");
  const unread = (m?.unread ?? []).join();
  useEffect(() => {
    if (!unread || tried.current === unread) return;
    tried.current = unread;
    const ids = unread.split(",").map(Number);
    setJudging(ids);
    api
      .judgeItems(id)
      .then(
        setM,
        () => {},
      )
      .finally(() => setJudging((js) => js.filter((j) => !ids.includes(j))));
  }, [id, unread]);

  /** 서버에 보내고 돌아온 회의로 화면을 바꾼다. 되면 펼친 줄을 접는다. 실패하면 false */
  async function run(send: () => Promise<Meeting | void>): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError("");
    try {
      setM((await send()) ?? (await api.meeting(id)));
      setUndo(null);
      setOpen(null);
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했어요. 다시 해 주세요.");
      return false;
    } finally {
      setBusy(false);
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

  if (m.state === "reading")
    return (
      <Focus title="회의를 읽고 있어요" sub="정한 것, 못 정한 것, 할 일을 찾는 중이에요. 화면을 닫아도 계속되니 나중에 다시 열어도 돼요." links={back}>
        <div className="meet-wait" role="status" aria-label="읽는 중" />
      </Focus>
    );
  if (m.state === "failed") {
    const kept = loadSaved<{ text: string; spoken: boolean }>(`meeting-${id}-text`);
    return (
      <Focus title="회의를 읽지 못했어요" sub="AI가 답하지 않았어요. 다시 읽거나 직접 적을 수 있어요." links={back}>
        {kept && (
          <button
            className="primary wide"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                const again = await api.createMeeting({ ...kept, held_on: m.held_on, people: m.people, told: true, use_ai: true, prev_id: m.prev_id ?? undefined });
                saveNow(`meeting-${again.id}-text`, kept);
                saveNow(`meeting-${id}-text`, undefined);
                await api.deleteMeeting(id).catch(() => {});
                onOpen(again.id);
              } catch (e) {
                setError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 잠시 뒤 다시 해 주세요.");
                setBusy(false);
              }
            }}
          >
            다시 읽기
          </button>
        )}
        <button className="ghost wide" disabled={busy} onClick={() => run(() => api.meetingByHand(id))}>
          직접 적기
        </button>
        {problem}
      </Focus>
    );
  }

  /** 문제가 흐린 안건은 첫 번째 다이아의 질문으로. 키우던 안건은 그 주제를 연다 */
  async function start(i: MeetingItem) {
    let idea: Idea | null = null;
    await run(async () => void (idea = (await api.startMeetingItem(i.id, { to: "discover" })).idea));
    if (idea) onStart(idea);
  }

  const spread = board && m.items.find((i) => i.id === board.item && (i.kind === "open" || i.kind === "idea"));
  if (spread)
    return (
      <Board
        key={`${board.item}-${board.way}`}
        item={spread}
        way={board.way}
        onBack={() => setBoard(null)}
        onOther={() => {
          const to = otherOf(spread);
          return run(async () => {
            const got = await api.editMeetingItem(spread.id, { way: to });
            setBoard(to === "problem" ? null : { item: spread.id, way: to });
            return got;
          });
        }}
        onDone={(x) => {
          setM(x);
          window.scrollTo({ top: 0 });
          setBoard(null);
          setOpen(null);
          const made = !["info", "talk"].includes(board.way);
          setUndo({
            done: made ? "정한 것에 넣었어요." : "다음 회의에서 볼 수 있게 남겼어요.",
            back: () => api.editMeetingItem(board.item, made ? { kind: "open" } : { status: "ok" }),
            made: made ? board.item : undefined,
          });
        }}
      />
    );

  const alive = (kind: ItemKind) => m.items.filter((i) => i.kind === kind && i.status !== "dropped");
  const opens = [...alive("open"), ...alive("idea")];
  const assumptions = alive("assumption");
  const decided = alive("decided");
  // 지금 볼 것: 지난번에 남은 것 → 못 정한 것 → 확인 안 하고 넘어간 것. 맨 위에 하나만 크게 보여 준다
  const queue: { kind: "left" | "open" | "guess"; why: string; item: MeetingItem }[] = [
    ...(m.before?.opens ?? []).filter((x) => !later.includes(x.item.id)).map((x) => ({ kind: "left" as const, why: "지난번에 못 정했어요. 이번에 정해졌나요?", item: x.item })),
    ...alive("open").filter((i) => i.status === "new" || i.status === "ok").map((item) => ({ kind: "open" as const, why: "아직 못 정했어요.", item })),
    ...assumptions.filter((i) => i.status === "new").map((item) => ({ kind: "guess" as const, why: "확인하지 않고 넘어갔어요. 정말 그런가요?", item })),
  ];
  const now = queue[0];
  const noWho = m.todos.filter((t) => !t.who && !t.done_at).length;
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

  const copy = (className: string) => (
    <button
      className={className}
      onClick={() =>
        (navigator.clipboard?.writeText(text) ?? Promise.reject()).then(
          () => setCopied(true),
          () => setError("복사하지 못했어요. 글을 길게 눌러 직접 복사해 주세요."),
        )
      }
    >
      {copied ? "복사했어요. 단톡방에 붙여 넣으세요" : "정리한 글 복사하기"}
    </button>
  );

  const parts = [
    { name: "정한 것", lines: decided.map((i) => i.text) },
    { name: "못 정한 것", lines: alive("open").map((i) => i.text + (i.line ? ` (${endOf(i)}: ${i.line})` : "")) },
    { name: "할 일", lines: m.todos.map(todoLine) },
    ...(late.length ? [{ name: "지난번부터 남은 할 일", lines: late.map(todoLine) }] : []),
  ];
  const text = [`${m.title} (${day(m.held_on)})`, ...parts.map((p) => `[${p.name}]\n${p.lines.map((l) => `- ${l}`).join("\n") || "- 없음"}`)].join("\n\n");
  const state = { skipped: "다음 회의에서 정하기", growing: "키우는 중", todo: "할 일로 남김", settled: "다음 회의에서 정함", carried: "다음 회의로 넘김", closed: "필요 없어짐" } as Record<string, string>;

  /** 안건을 치우거나 정한다. 잘못 눌렀으면 되돌릴 수 있게 남긴다 */
  const settle = async (done: string, send: () => Promise<Meeting>, back: () => Promise<Meeting | void>, made?: number) => {
    if (await run(send)) setUndo({ done, back, made });
  };
  /** 정한 것을 작게 시험해 보기. 고르면 할 일이 된다 */
  const trial = (i: MeetingItem) => (
    <TrialLink
      key={i.id}
      id={`item-${i.id}`}
      conclusion={i.text}
      auto={undo?.made === i.id}
      busy={busy}
      load={(asked) => api.itemTrial(i.id, asked)}
      onPick={(t) => settle("할 일에 넣었어요.", () => api.addTodo(m.id, { text: t }), undoTodo(t))}
    />
  );
  const undoTodo = (text: string) => async () => {
    const t = (await api.meeting(m.id)).todos.filter((x) => x.text === text).pop();
    if (t) await api.deleteTodo(t.id);
  };
  const made = decided.find((i) => i.id === undo?.made);
  const decide = (i: MeetingItem, text: string) =>
    settle("정한 것에 넣었어요.", () => api.editMeetingItem(i.id, { kind: "decided", text }), () => api.editMeetingItem(i.id, { kind: "open" }), i.id);
  const toTodo = (i: MeetingItem, text: string) =>
    settle("할 일로 옮겼어요.", () => api.addTodo(m.id, { text, item_id: i.id }), async () => {
      const t = (await api.meeting(m.id)).todos.find((x) => x.item_id === i.id);
      if (t) await api.deleteTodo(t.id);
    });
  const toNext = (i: MeetingItem) =>
    settle("다음 회의에서 정하기로 했어요.", () => api.editMeetingItem(i.id, { status: "skipped" }), () => api.editMeetingItem(i.id, { status: "ok" }));

  /** 문제부터 찾을 안건이 아닐 때 다음 방법으로. 다른 유형에서는 카드 화면 안에 같은 버튼이 있다 */
  const swap = (i: MeetingItem) => {
    const was = wayOf(i);
    const to = otherOf(i);
    return settle(
      `"${to === "problem" ? FIND : boardAct(to)}"로 바꿨어요.`,
      () => api.editMeetingItem(i.id, { way: to }),
      () => api.editMeetingItem(i.id, { way: was }),
    );
  };
  /** 못 정한 것 하나. 유형에 맞는 일 하나만 크게 보여 준다 */
  const openBody = (i: MeetingItem) => {
    const r = i.route;
    const way = wayOf(i);
    if (judging.includes(i.id) && way !== "choose" && !i.idea_id)
      return (
        <p className="small muted" role="status">
          이 안건에 맞는 방법을 찾는 중이에요…
        </p>
      );
    return (
      <>
        {r?.why && <p className="small muted">{r.why}</p>}
        {i.line && (
          <p>
            <span className="small muted">{endOf(i)}</span>
            <br />
            {i.line}
          </p>
        )}
        <button className="primary wide" disabled={busy} onClick={() => (i.idea_id || way === "problem" ? start(i) : setBoard({ item: i.id, way }))}>
          {way === "problem" ? (i.idea_id ? "문제 이어서 찾기" : FIND) : i.idea_id ? "이어서 키우기" : boardAct(way)}
        </button>
        <Rest
          lead={
            way === "problem" && (
              <button className="link small" disabled={busy} onClick={() => swap(i)}>
                다른 방법으로
              </button>
            )
          }
        >
          <Quote item={i} />
          <Add label="정한 답 직접 적기" button="정했어요" busy={busy} onAdd={(t) => decide(i, t).then(() => true)} />
          {way === "info" && i.status !== "todo" && (
            <button className="link small" disabled={busy} onClick={() => toTodo(i, r?.next || `알아보기: ${i.text}`)}>
              할 일로 남기기
            </button>
          )}
          {i.status !== "skipped" && (
            <button className="link small" disabled={busy} onClick={() => toNext(i)}>
              다음 회의로 넘기기
            </button>
          )}
          {itemEdit(i)}
        </Rest>
      </>
    );
  };
  /** 확인 안 하고 넘어간 것 하나에 할 수 있는 일 */
  const guessBody = (i: MeetingItem) => (
    <>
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
      <Rest>
        {i.status === "new" && (
          <button className="link small" disabled={busy} onClick={() => run(() => api.editMeetingItem(i.id, { status: "skipped" }))}>
            넘어가기
          </button>
        )}
        {itemEdit(i)}
      </Rest>
    </>
  );

  return (
    <section>
      <p className="meet-head small muted">
        {day(m.held_on)} · {m.title}
      </p>
      {undo && (
        <p className="meet-undo small" role="status">
          {undo.done}
          <button className="link small" disabled={busy} onClick={() => run(undo.back)}>
            되돌리기
          </button>
        </p>
      )}
      {made && (
        <div className="meet-made">
          <b>{made.text}</b>
          {trial(made)}
        </div>
      )}
      {now ? (
        <div className="meet-now" aria-live="polite">
          <p className="meet-badge">지금 볼 것 {queue.length}개</p>
          <p className="small meet-why">{now.kind === "open" ? WAYS[wayOf(now.item)] : now.why}</p>
          <h2>{now.item.text}</h2>
          {/* 쓰다 만 글이 다음 안건으로 따라가지 않게 */}
          <Fragment key={now.item.id}>{now.kind === "left" ? <LeftBody m={m} item={now.item} busy={busy} run={run} onLater={() => setLater([...later, now.item.id])} /> : now.kind === "open" ? openBody(now.item) : guessBody(now.item)}</Fragment>
          {open === null && problem}
        </div>
      ) : (
        <div className="meet-now done">
          <p className="meet-badge">다 봤어요</p>
          <h2>{m.todos.length + late.length > 0 ? "할 일만 확인하고 팀에 보내세요" : "정리한 글을 팀에 보내세요"}</h2>
          {copy("primary wide")}
          <button className="ghost wide" onClick={onNext}>
            다음 회의 이어서 하기
          </button>
          {open === null && problem}
        </div>
      )}

      <Section name="할 일" count={m.todos.length} alert={noWho > 0 && `담당자 없음 ${noWho}`} start>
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
      </Section>

      <Section name="정한 것" count={decided.length}>
        <ul className="meet-rows">
          {decided.map((i) => (
            <Row key={i.id} {...row(`i${i.id}`)} text={i.text} hint={i.asked && i.asked !== i.text ? `못 정했던 것: ${i.asked}` : undefined}>
              <Quote item={i} />
              {i.asked && i.id !== made?.id && trial(i)}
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
      </Section>

      <Section name="못 정한 것" count={opens.length}>
        <ul className="meet-rows">
          {opens.map((i) => (
            <Row
              key={i.id}
              {...row(`i${i.id}`)}
              text={i.text}
              hint={[i.kind === "idea" && "더 볼 아이디어", state[i.status] ?? (i.kind === "open" && WAYS[wayOf(i)]), i.line].filter(Boolean).join(" · ")}
            >
              {openBody(i)}
            </Row>
          ))}
        </ul>
        {add("open", "못 정한 것 적기")}
      </Section>

      {assumptions.length > 0 && (
        <Section name="확인 안 하고 넘어간 것" count={assumptions.length}>
          <ul className="meet-rows">
            {assumptions.map((i) => (
              <Row key={i.id} {...row(`i${i.id}`)} text={i.text} hint={{ checked: "확인함", todo: "할 일로 남김" }[i.status as string]}>
                {guessBody(i)}
              </Row>
            ))}
          </ul>
        </Section>
      )}

      {m.before && <Before m={m} before={m.before} busy={busy} run={run} row={row} />}

      {now && copy("ghost wide meet-copy")}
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

/** 접어 두는 묶음. 펼치기 전에는 이름과 개수만 보인다 */
function Section({ name, count, alert, start = false, children }: { name: string; count: number; alert?: string | false; start?: boolean; children: ReactNode }) {
  return (
    <details className="meet-section" open={start}>
      <summary>
        <span>
          {name} <b>{count}</b>
        </span>
        {alert && <span className="meet-alert">{alert}</span>}
      </summary>
      {children}
    </details>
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
  if (!item?.quote || item.quote === item.text) return null; // 같은 말을 두 번 보여 주지 않는다
  return (
    <blockquote className="meet-quote small muted" aria-label="회의에서 한 말">
      {item.quote.split("\n").map((q, i) => (
        <p key={i}>{q}</p>
      ))}
    </blockquote>
  );
}

/** 가끔만 쓰는 일은 ⋯ 안에 둔다 */
function Rest({ lead, children }: { lead?: ReactNode; children: ReactNode }) {
  const [on, setOn] = useState(false);
  return (
    <>
      <div className="meet-foot">
        {lead ?? <span />}
        <button className="link" aria-label="더 보기" aria-expanded={on} onClick={() => setOn(!on)}>
          ⋯
        </button>
      </div>
      {on && <div className="meet-rest">{children}</div>}
    </>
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
/** 지난번에 못 정한 것 하나에 답하기 */
function LeftBody({ m, item: i, busy, run, onLater }: { m: Meeting; item: MeetingItem; busy: boolean; run: Run; onLater?: () => void }) {
  const [settled, setSettled] = useState(false);
  const found = m.items.filter((i) => i.kind === "decided" && i.status !== "dropped" && !i.from_item_id);
  return (
    <>
      {i.line && (
        <p>
          <span className="small muted">{endOf(i)}</span>
          <br />
          {i.line}
        </p>
      )}
      {settled ? (
        <>
          {found.length > 0 && <p className="small muted">어떻게 정했나요? 이번에 정한 것 중에 있으면 고르세요</p>}
          <div className="meet-pick">
            {found.map((f) => (
              <button key={f.id} className="ghost" disabled={busy} onClick={() => run(() => api.carry(m.id, { item_id: i.id, to: "decided", match_id: f.id }))}>
                {f.text}
              </button>
            ))}
          </div>
          <Add label="정한 내용 직접 적기" button="정했어요" busy={busy} onAdd={(text) => run(() => api.carry(m.id, { item_id: i.id, to: "decided", text }))} />
        </>
      ) : (
        <div className="meet-pick">
          <button className="ghost" disabled={busy} onClick={() => setSettled(true)}>
            정했어요
          </button>
          <button className="ghost" disabled={busy} onClick={() => run(() => api.carry(m.id, { item_id: i.id, to: "open" }))}>
            아직 못 정했어요
          </button>
        </div>
      )}
      <Rest>
        <button className="link small" disabled={busy} onClick={() => run(() => api.carry(m.id, { item_id: i.id, to: "closed" }))}>
          이제 필요 없어요
        </button>
        {onLater && (
          <button className="link small" disabled={busy} onClick={onLater}>
            넘어가기
          </button>
        )}
      </Rest>
    </>
  );
}

function Before({ m, before, busy, run, row }: { m: Meeting; before: Leftovers; busy: boolean; run: Run; row: (key: string) => RowState }) {
  if (!before.opens.length && !before.todos.length && !before.answered.length) return null;
  return (
    <Section name="지난번에 남은 것" count={before.opens.length + before.todos.filter((x) => !x.todo.done_at).length}>
      <ul className="meet-rows">
        {before.opens.map(({ item: i }) => (
          <Row key={i.id} {...row(`b${i.id}`)} text={i.text} hint="이번에 정해졌나요?">
            <LeftBody m={m} item={i} busy={busy} run={run} />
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
    </Section>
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
