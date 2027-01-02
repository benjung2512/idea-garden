import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { Focus, Loading } from "../components/Focus";
import type { Idea, Quick as Path, QuickStep, Stage } from "../types";
import type { JourneyStage } from "./Journeys";

const ASK: Record<QuickStep, { name: string; title: string; write: string; stage: Stage; long: JourneyStage }> = {
  pain: { name: "힘든 점", title: "누가 언제 가장 힘들까요?", write: "누가, 언제, 무엇이 힘든지 직접 적기", stage: "discover", long: "discover" },
  problem: { name: "풀 문제", title: "어떤 문제를 풀어 볼까요?", write: "어떻게 하면 …할 수 있을까?", stage: "define", long: "define" },
  solution: { name: "해결책", title: "어떻게 풀어 볼까요?", write: "해결책 직접 적기", stage: "develop", long: "grow" },
  next: { name: "먼저 해 볼 일", title: "무엇부터 해 볼까요?", write: "해 볼 일 직접 적기", stage: "deliver", long: "grow" },
};

/** 짧은 길: 한 화면에서 단계마다 추천 하나를 고르거나 직접 적어 결론까지 간다. 고른 줄을 누르면 다시 고를 수 있다. */
export default function Quick({
  idea,
  onBack,
  onStage,
  onMeeting,
  onLong,
}: {
  idea: Idea;
  onBack: () => void;
  onStage: (s: Stage | null) => void;
  onMeeting: (id: number) => void;
  onLong: (stage: JourneyStage) => void;
}) {
  const [path, setPath] = useState<Path | null>(null);
  const [open, setOpen] = useState<QuickStep | null>(null); // 다시 고르려고 연 단계. 없으면 지금 고를 단계
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [asking, setAsking] = useState(false);
  const [askError, setAskError] = useState("");
  const turn = useRef(0); // 고를 때마다 올린다. 그 전에 부탁한 추천이 늦게 와도 화면을 되돌리지 않게

  const step = open ?? path?.now ?? null;
  const here = path?.steps.find((s) => s.key === step);

  useEffect(() => {
    let gone = false;
    api.quick(idea.id).then(
      (p) => !gone && setPath(p),
      (e) => !gone && setError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 다시 열어 주세요."),
    );
    return () => {
      gone = true;
      turn.current = -1;
      onStage(null);
    };
  }, [idea.id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (path) onStage(step ? ASK[step].stage : "deliver");
  }, [step, !path]); // eslint-disable-line react-hooks/exhaustive-deps

  async function suggest(s: QuickStep, more = false) {
    const mine = turn.current;
    setAsking(true);
    setAskError("");
    try {
      const p = await api.quickOptions(idea.id, s, more);
      if (turn.current === mine) setPath(p);
    } catch (e) {
      if (turn.current === mine) setAskError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 잠시 뒤 다시 해 주세요.");
    } finally {
      if (turn.current === mine) setAsking(false);
    }
  }

  /** 다른 단계로 옮겨 간다. 기다리던 추천은 버린다 */
  function go(s: QuickStep | null) {
    turn.current += 1;
    setAsking(false);
    setAskError("");
    setError("");
    setOpen(s);
  }

  // 단계가 열리면 추천을 바로 받는다
  useEffect(() => {
    if (path?.auto && step && !busy && !(here?.options.length)) suggest(step);
  }, [step, !path, busy]); // eslint-disable-line react-hooks/exhaustive-deps

  async function pick(s: QuickStep, text: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const p = await api.quickPick(idea.id, s, text);
      go(null);
      setPath(p);
      window.scrollTo({ top: 0 });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했어요. 다시 해 주세요.");
    } finally {
      setBusy(false);
    }
  }

  const back = (
    <button className="link small" onClick={onBack}>
      키우는 아이디어 목록으로
    </button>
  );
  if (!path)
    return error ? (
      <Focus title="주제를 열 수 없어요" links={back}>
        <p className="error" role="alert">
          {error}
        </p>
      </Focus>
    ) : (
      <Loading text="주제를 여는 중…" />
    );

  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );
  const order = path.steps.map((s) => s.key);
  const picked = path.steps.filter((s) => s.pick && s.key !== step);
  const has = (k: QuickStep) => path.steps.find((s) => s.key === k)?.pick;
  const longStage: JourneyStage = step ? ASK[step].long : "grow";

  return (
    <section>
      <p className="meet-head small muted">{idea.raw_text}</p>
      {step ? (
        <div className="meet-now" aria-live="polite">
          <p className="meet-badge">
            {order.includes(step) ? `${order.indexOf(step) + 1}/${order.length} · ` : ""}
            {ASK[step].name}
          </p>
          <h2>{ASK[step].title}</h2>
          {here?.pick?.stale && (
            <div className="quick-kept">
              <p className="small muted">앞에서 고른 것이 바뀌었어요. 전에 고른 것을 그대로 둘까요?</p>
              <button className="choice" disabled={busy} onClick={() => pick(step, here.pick!.text)}>
                <span>{here.pick.text}</span>
                <span className="choice-hint">그대로 두기</span>
              </button>
            </div>
          )}
          <div className="meet-options">
            {asking && !here?.options.length ? (
              <p className="small muted" role="status">
                고를 만한 것을 찾는 중이에요…
              </p>
            ) : (
              <>
                {!!here?.options.length && <p className="small muted">AI가 낸 추천이에요. 맞는 것을 고르거나 직접 적어요.</p>}
                {here?.options.map((o) => (
                  <button key={o.text} className={`choice${here.pick?.text === o.text ? " on" : ""}`} disabled={busy} onClick={() => pick(step, o.text)}>
                    <span>{o.text}</span>
                    {o.why && <span className="choice-hint">{o.why}</span>}
                  </button>
                ))}
                {askError && (
                  <p className="error" role="alert">
                    {askError}
                  </p>
                )}
                <button className="link small" disabled={busy || asking} onClick={() => suggest(step, !!here?.options.length)}>
                  {asking ? "찾는 중…" : here?.options.length ? "다른 추천 보기" : "AI 추천 받기"}
                </button>
              </>
            )}
          </div>
          <Write key={step} label={ASK[step].write} was={here?.pick?.text ?? ""} busy={busy} onSave={(t) => pick(step, t)} />
          {problem}
          {open ? (
            <button className="link small" onClick={() => go(null)}>
              그만두기
            </button>
          ) : (
            step === "pain" && (
              <button className="link small" onClick={() => go("problem")}>
                문제는 이미 분명해요
              </button>
            )
          )}
        </div>
      ) : (
        <Ending path={path} onMeeting={onMeeting} onDone={() => api.quick(idea.id).then(setPath, () => {})} />
      )}

      {picked.length > 0 && (
        <ul className="meet-rows quick-picked">
          {picked.map((s) => (
            <li key={s.key}>
              <div className="meet-line">
                <button className="meet-open" disabled={busy} aria-label={`${ASK[s.key].name} 다시 고르기`} onClick={() => go(s.key)}>
                  <span>
                    <span className="small muted">{ASK[s.key].name}</span>
                    {s.pick!.text}
                  </span>
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      <div className="focus-links">
        {back}
        {!order.includes("pain") && open !== "pain" && (
          <button className="link small" disabled={busy} onClick={() => go("pain")}>
            문제부터 다시 찾기
          </button>
        )}
        <button
          className="link small"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            try {
              if (has("pain") || has("problem")) await api.quickKeep(idea.id);
              onLong(longStage);
            } catch (e) {
              setError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 다시 해 주세요.");
              setBusy(false);
            }
          }}
        >
          질문에 답하며 천천히 하기
        </button>
      </div>
    </section>
  );
}

/** 직접 적기. 이미 고른 것이 있으면 그 글을 고쳐 쓸 수 있다 */
function Write({ label, was, busy, onSave }: { label: string; was: string; busy: boolean; onSave: (text: string) => void }) {
  const [text, setText] = useState(was);
  return (
    <form
      className="meet-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (text.trim()) onSave(text.trim());
      }}
    >
      <textarea rows={2} value={text} maxLength={500} aria-label={label} placeholder={label} onChange={(e) => setText(e.target.value)} />
      <button className="ghost" disabled={busy || !text.trim()}>
        이걸로 하기
      </button>
    </form>
  );
}

/** 결론 카드: 해결책 한 문장과 먼저 해 볼 일 */
function Ending({ path, onMeeting, onDone }: { path: Path; onMeeting: (id: number) => void; onDone: () => void }) {
  const [copied, setCopied] = useState(false);
  const [telling, setTelling] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const at = (k: QuickStep) => path.steps.find((s) => s.key === k)?.pick?.text ?? "";
  const text = `[풀 문제] ${at("problem")}\n[결론] ${at("solution")}\n[먼저 해 볼 일] ${at("next")}`;
  return (
    <div className="meet-now done">
      <p className="meet-badge">결론이 나왔어요</p>
      <h2>{at("solution")}</h2>
      <p>
        <span className="small muted">먼저 해 볼 일</span>
        <br />
        {at("next")}
      </p>
      {path.meeting_id !== null ? (
        <>
          <p className="small muted">결론은 회의의 정한 것에, 먼저 해 볼 일은 할 일에 넣었어요.</p>
          <button className="primary wide" onClick={() => onMeeting(path.meeting_id!)}>
            회의로 돌아가기
          </button>
        </>
      ) : path.mission_id === null ? (
        <p className="small muted">해 본 결과를 카드로 남겼어요.</p>
      ) : telling ? (
        <form
          className="meet-form"
          onSubmit={async (e) => {
            e.preventDefault();
            const result = String(new FormData(e.currentTarget).get("result") ?? "").trim();
            if (!result) return;
            setBusy(true);
            try {
              await api.editMission(path.mission_id!, { status: "done", result });
              onDone();
            } catch (err) {
              setError(err instanceof ApiError ? err.message : "저장하지 못했어요. 다시 해 주세요.");
              setBusy(false);
            }
          }}
        >
          <textarea name="result" rows={2} autoFocus maxLength={500} aria-label="해 보고 알게 된 것" placeholder="해 보고 알게 된 것" />
          <button className="primary wide" disabled={busy}>
            남기기
          </button>
        </form>
      ) : (
        <button className="primary wide" onClick={() => setTelling(true)}>
          해 봤어요, 결과 적기
        </button>
      )}
      <button
        className="ghost wide"
        onClick={() =>
          (navigator.clipboard?.writeText(text) ?? Promise.reject()).then(
            () => setCopied(true),
            () => setError("복사하지 못했어요. 글을 길게 눌러 직접 복사해 주세요."),
          )
        }
      >
        {copied ? "복사했어요" : "결론 복사하기"}
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
