import { useEffect, useState } from "react";
import { api, ApiError, IS_DEMO } from "../api";
import ImportText from "../components/ImportText";
import { saveNow, useSaved } from "../resume";
import type { Idea, Leftovers, MeetingOptions, MeetingSummary, Todo } from "../types";
import MeetingView, { day } from "./MeetingView";

/** 폰 시계 기준 오늘 (toISOString은 한국에서 아침 9시 전이면 어제가 된다) */
function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

const todoLine = (t: Todo) => [t.text, t.who, t.due_on && `${day(t.due_on)}까지`].filter(Boolean).join(" · ");

function agendaText(left: Leftovers): string {
  const part = (name: string, lines: string[]) => (lines.length ? [`[${name}]\n${lines.map((l) => `- ${l}`).join("\n")}`] : []);
  return [
    `${left.title} (${day(left.held_on)})에서 남은 것`,
    ...part("이번에 정할 것", left.opens.map((x) => x.item.text)),
    ...part("했는지 확인할 것", left.todos.map((x) => todoLine(x.todo))),
  ].join("\n\n");
}

/** 회의를 시작할 때 볼 것: 지난번에 못 정한 것과 하기로 한 일 */
function Agenda({ left, copied, onCopy }: { left: Leftovers; copied: boolean; onCopy: () => void }) {
  if (!left.opens.length && !left.todos.length) return <p className="small muted">지난 회의에서 남은 것이 없어요.</p>;
  return (
    <div className="card meet-agenda">
      <p>
        <strong>이번 회의에서 먼저 볼 것</strong>
      </p>
      {left.opens.length > 0 && (
        <>
          <p className="small muted">지난번에 못 정한 것</p>
          <ul className="meet-sum">
            {left.opens.map((x) => (
              <li key={x.item.id}>{x.item.text}</li>
            ))}
          </ul>
        </>
      )}
      {left.todos.length > 0 && (
        <>
          <p className="small muted">하기로 한 일</p>
          <ul className="meet-sum">
            {left.todos.map((x) => (
              <li key={x.todo.id}>{todoLine(x.todo)}</li>
            ))}
          </ul>
        </>
      )}
      <button className="link small" onClick={onCopy}>
        {copied ? "복사했어요" : "안건으로 복사하기"}
      </button>
      <p className="small muted">회의를 마치고 녹음이나 녹취록을 넣으면 정해졌는지 함께 볼 수 있어요.</p>
    </div>
  );
}

/** 회의 탭: 회의를 넣고, 회의마다 결론 확인부터 할 일까지 이어 간다. */
export default function Meetings({
  openId,
  onOpen,
  onStart,
  onMap,
}: {
  openId: number | null;
  onOpen: (id: number | null) => void;
  onStart: (idea: Idea) => void;
  onMap: (mapId: number) => void;
}) {
  const [options, setOptions] = useState<MeetingOptions | null>(null);
  const [list, setList] = useState<MeetingSummary[]>([]);
  const [todos, setTodos] = useState<{ todo: Todo; meeting_title: string }[]>([]);
  const [title, setTitle] = useSaved("meeting-title", "");
  const [people, setPeople] = useSaved("meeting-people", "");
  const [heldOn, setHeldOn] = useState(today);
  const [told, setTold] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [prevId, setPrevId] = useSaved<number | null>("meeting-prev", null); // 이어지는 지난 회의
  const [left, setLeft] = useState<Leftovers | null>(null);
  const [copied, setCopied] = useState(false);
  const [retry, setRetry] = useState<{ text: string; spoken: boolean } | null>(null); // AI가 안 될 때 그 글로 직접 정리하기

  useEffect(() => {
    if (openId !== null || IS_DEMO) return;
    const fail = () => setError("불러오지 못했어요. 잠시 뒤 다시 열어 주세요.");
    api.meetingOptions().then(setOptions, fail);
    api.meetings().then((xs) => {
      setList(xs);
      setPrevId((id) => (xs.some((x) => x.id === id) ? id : null));
    }, fail);
    api.openTodos().then(setTodos, fail);
  }, [openId]);

  useEffect(() => {
    setLeft(null);
    setCopied(false);
    if (openId !== null || prevId === null || IS_DEMO) return;
    let gone = false;
    api.leftovers(prevId).then(
      (x) => !gone && setLeft(x),
      () => !gone && setError("지난 회의에서 남은 것을 불러오지 못했어요. 잠시 뒤 다시 골라 주세요."),
    );
    return () => {
      gone = true;
    };
  }, [openId, prevId]);

  if (IS_DEMO)
    return (
      <section>
        <h3>회의에서 시작</h3>
        <p className="small muted">체험판에서는 회의 정리를 쓸 수 없어요.</p>
      </section>
    );

  if (openId !== null)
    return (
      <MeetingView
        key={openId}
        id={openId}
        onBack={() => onOpen(null)}
        onOpen={onOpen}
        onNext={() => {
          setPrevId(openId);
          onOpen(null);
          window.scrollTo({ top: 0 });
        }}
        onStart={onStart}
        onMap={onMap}
      />
    );

  async function make(text: string, spoken: boolean, useAi: boolean): Promise<boolean> {
    setError("");
    setRetry(null);
    setBusy(true);
    try {
      const m = await api.createMeeting({
        text,
        spoken,
        title: title.trim() || undefined,
        held_on: heldOn,
        people: people.split(/[,，\n]/).map((p) => p.trim().slice(0, 40)).filter(Boolean).slice(0, 30),
        told,
        use_ai: useAi,
        prev_id: prevId ?? undefined,
      });
      setTitle("");
      setPrevId(null);
      if (m.state === "reading") saveNow(`meeting-${m.id}-text`, { text, spoken }); // 읽지 못했을 때 다시 읽으려고, 다 읽을 때까지만
      onOpen(m.id);
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 잠시 뒤 다시 해 주세요.");
      if (e instanceof ApiError && e.code === "no_credit") setRetry({ text, spoken });
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (busy)
    return (
      <div className="focus">
        <p className="muted" role="status">
          회의를 보내는 중이에요…
        </p>
      </div>
    );

  const budget = options?.budget;
  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );

  return (
    <section>
      {budget && budget.level !== "ok" && (
        <p className="meet-budget" role="status">
          {budget.level === "near"
            ? `충전한 AI 금액 $${budget.credit_usd} 가운데 $${budget.spent_usd.toFixed(2)}를 썼어요. 다 쓰면 AI가 멈추고, 자동으로 결제하지는 않아요.`
            : `충전한 AI 금액 $${budget.credit_usd}를 다 써서 회의 AI를 멈췄어요. 더 쓰려면 직접 충전해야 해요.`}
        </p>
      )}
      {options && !options.available ? (
        <p className="small muted">이 서버에서는 회의를 정리할 수 없어요.</p>
      ) : (
        <>
          <div className="meet-now">
            <h2>회의를 넣으면 정한 것과 할 일을 정리해 드려요</h2>
            <label className={`check meet-told${told ? "" : " first"}`}>
              <input type="checkbox" checked={told} onChange={(e) => setTold(e.target.checked)} />
              <span>
                참석자에게 녹음하고 AI로 정리한다고 알렸어요
                <br />
                <span className="muted">회의 글은 이름까지 그대로 OpenAI로 가요. OpenAI는 이 글을 학습에 쓰지 않고, 최대 30일 보관한 뒤 지워요.</span>
              </span>
            </label>
            <ImportText locked={!told} meeting={(text, spoken) => make(text, spoken, options?.ai ?? true)} />
            {problem}
          </div>
          {list.length > 0 && (
            <label className="meet-date">
              <span>지난 회의에 이어서</span>
              <select value={prevId ?? ""} onChange={(e) => setPrevId(e.target.value ? Number(e.target.value) : null)}>
                <option value="">새로 시작하는 회의</option>
                {list.map((x) => (
                  <option key={x.id} value={x.id}>
                    {day(x.held_on)} · {x.title}
                  </option>
                ))}
              </select>
            </label>
          )}
          {left && <Agenda left={left} copied={copied} onCopy={() => navigator.clipboard?.writeText(agendaText(left)).then(() => setCopied(true), () => setError("복사하지 못했어요. 글을 길게 눌러 직접 복사해 주세요."))} />}
          <details className="meet-extra">
            <summary className="small">제목·참석자·날짜 직접 적기 (안 적어도 돼요)</summary>
            <div className="meet-form">
              <input value={title} maxLength={200} aria-label="회의 제목" placeholder="회의 제목 (비워도 돼요)" onChange={(e) => setTitle(e.target.value)} />
              <input value={people} maxLength={600} aria-label="참석자" placeholder="참석자 (쉼표로 나눠서: 민지, 준호)" onChange={(e) => setPeople(e.target.value)} />
              <label className="meet-date">
                <span>회의한 날</span>
                <input type="date" value={heldOn} onChange={(e) => e.target.value && setHeldOn(e.target.value)} />
              </label>
            </div>
          </details>
          {options && !options.ai && <p className="small muted">지금은 AI를 쓸 수 없어서, 넣은 뒤 정한 것과 할 일을 직접 적어야 해요.</p>}
        </>
      )}
      {retry && (
        <button className="ghost wide" onClick={() => make(retry.text, retry.spoken, false)}>
          AI 없이 직접 정리하기
        </button>
      )}

      {list.length > 0 && (
        <>
          <h3>내 회의</h3>
          {list.map((m) => {
            const mine = todos.filter((x) => x.todo.meeting_id === m.id).map((x) => x.todo);
            const about = `${day(m.held_on)} · ${{ reading: "읽는 중", failed: "읽지 못했어요", ready: `못 정한 것 ${m.open} · 남은 할 일 ${mine.length}` }[m.state]}`;
            if (!mine.length)
              return (
                <button key={m.id} className="def-item journey-item" onClick={() => onOpen(m.id)}>
                  <strong>{m.title}</strong>
                  <span className="small muted">{about}</span>
                </button>
              );
            const late = mine.filter((t) => t.due_on && t.due_on < today()).length;
            return (
              <details key={m.id} className="def-item meet-group">
                <summary>
                  <span>
                    <strong>{m.title}</strong>
                    <span className="small muted">{about}</span>
                  </span>
                  {late > 0 && <span className="meet-alert">기한 지남 {late}</span>}
                </summary>
                <ul className="meet-todos">
                  {mine.map((t) => (
                    <li key={t.id}>
                      <label className="check">
                        <input
                          type="checkbox"
                          checked={false}
                          onChange={async () => {
                            try {
                              await api.editTodo(t.id, { done: true });
                              setTodos((xs) => xs.filter((x) => x.todo.id !== t.id));
                            } catch {
                              setError("끝냄으로 바꾸지 못했어요. 다시 눌러 주세요.");
                            }
                          }}
                        />
                        <span>
                          {t.text}
                          <br />
                          <span className="muted">{[t.who ?? "담당자 없음", t.due_on ? `${day(t.due_on)}까지` : "날짜 없음"].join(" · ")}</span>
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
                <button className="ghost wide" onClick={() => onOpen(m.id)}>
                  회의 열기
                </button>
              </details>
            );
          })}
        </>
      )}
    </section>
  );
}
