import { useEffect, useState } from "react";
import { api, ApiError, IS_DEMO } from "../api";
import ImportText from "../components/ImportText";
import { useSaved } from "../resume";
import type { Idea, MeetingOptions, MeetingSummary, Todo } from "../types";
import MeetingView, { day } from "./MeetingView";

/** 폰 시계 기준 오늘 (toISOString은 한국에서 아침 9시 전이면 어제가 된다) */
function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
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
  const [retry, setRetry] = useState<{ text: string; spoken: boolean } | null>(null); // AI가 안 될 때 그 글로 직접 정리하기

  useEffect(() => {
    if (openId !== null || IS_DEMO) return;
    const fail = () => setError("불러오지 못했어요. 잠시 뒤 다시 열어 주세요.");
    api.meetingOptions().then(setOptions, fail);
    api.meetings().then(setList, fail);
    api.openTodos().then(setTodos, fail);
  }, [openId]);

  if (IS_DEMO)
    return (
      <section>
        <h3>회의에서 시작</h3>
        <p className="small muted">체험판에서는 회의 정리를 쓸 수 없어요.</p>
      </section>
    );

  if (openId !== null) return <MeetingView key={openId} id={openId} onBack={() => onOpen(null)} onStart={onStart} onMap={onMap} />;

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
      });
      setTitle("");
      onOpen(m.id);
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 잠시 뒤 다시 해 주세요.");
      if (e instanceof ApiError && (e.code === "ai_failed" || e.code === "no_credit")) setRetry({ text, spoken });
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (busy)
    return (
      <div className="focus">
        <p className="muted" role="status">
          회의에서 정한 것과 못 정한 것을 찾는 중이에요. 길면 2분쯤 걸려요.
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
      <h3>회의에서 시작</h3>
      {options && !options.available ? (
        <p className="small muted">이 서버에서는 회의를 정리할 수 없어요.</p>
      ) : (
        <>
          <div className="meet-form">
            <input value={title} maxLength={200} aria-label="회의 제목" placeholder="회의 제목 (비워도 돼요)" onChange={(e) => setTitle(e.target.value)} />
            <input value={people} maxLength={600} aria-label="참석자" placeholder="참석자 (쉼표로 나눠서: 민지, 준호)" onChange={(e) => setPeople(e.target.value)} />
            <label className="meet-date">
              <span>회의한 날</span>
              <input type="date" value={heldOn} onChange={(e) => e.target.value && setHeldOn(e.target.value)} />
            </label>
            <label className="check">
              <input type="checkbox" checked={told} onChange={(e) => setTold(e.target.checked)} />
              <span>
                참석자에게 녹음하고 AI로 정리한다고 알렸어요
                <br />
                <span className="muted">회의 글은 이름까지 그대로 OpenAI로 가요. OpenAI는 이 글을 학습에 쓰지 않고, 최대 30일 보관한 뒤 지워요.</span>
              </span>
            </label>
          </div>
          {told ? (
            <div className="map-import">
              <ImportText meeting={(text, spoken) => make(text, spoken, options?.ai ?? true)} />
            </div>
          ) : (
            <p className="small muted">확인하면 녹음이나 녹취록을 넣을 수 있어요.</p>
          )}
          {options && !options.ai && <p className="small muted">지금은 AI를 쓸 수 없어서, 넣은 뒤 정한 것과 할 일을 직접 적어야 해요.</p>}
        </>
      )}
      {problem}
      {retry && (
        <button className="ghost wide" onClick={() => make(retry.text, retry.spoken, false)}>
          AI 없이 직접 정리하기
        </button>
      )}

      {todos.length > 0 && (
        <>
          <h3>남은 할 일</h3>
          <ul className="meet-todos">
            {todos.map(({ todo: t, meeting_title }) => (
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
                    <span className="muted">
                      {[t.who, t.due_on && `${day(t.due_on)}까지`, meeting_title].filter(Boolean).join(" · ")}
                    </span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </>
      )}

      {list.length > 0 && (
        <>
          <h3>지난 회의</h3>
          {list.map((m) => (
            <button key={m.id} className="def-item journey-item" onClick={() => onOpen(m.id)}>
              <strong>{m.title}</strong>
              <span className="small muted">
                {day(m.held_on)} · 정한 것 {m.decided} · 못 정한 것 {m.open} · 남은 할 일 {m.todos_left}
              </span>
            </button>
          ))}
        </>
      )}
    </section>
  );
}
