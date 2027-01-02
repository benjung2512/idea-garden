import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { Focus, Loading } from "../components/Focus";
import Cards from "../components/Cards";
import TrialLink from "../components/TrialLink";
import SpreadMap from "../components/SpreadMap";
import { useSaved } from "../resume";
import type { Idea, Quick as Path, QuickBranch, QuickGather, QuickStep, Stage } from "../types";
import type { JourneyStage } from "./Journeys";

type Ask = { name: string; badge: string; title: string; write: string; stage: Stage; long: JourneyStage };
/** 화면에 보이는 단계 이름과 질문은 모두 여기서 바꾼다 */
const ASK: Record<QuickStep, Ask> = {
  pain: { name: "힘든 점", badge: "막 적어 보기", title: "가장 최근에 불편했던 순간은 언제였나요?", write: "한 줄에 하나씩, 짧게 적어도 돼요.", stage: "discover", long: "discover" },
  problem: { name: "풀 문제", badge: "풀 문제 정하기", title: "그래서 어떤 문제를 풀까요?", write: "어떻게 하면 …할 수 있을까?", stage: "define", long: "define" },
  ideas: { name: "아이디어", badge: "아이디어 모으기", title: "이 문제를 줄이려면 무엇 하나를 바꿔 볼까요?", write: "한 줄에 하나씩, 짧게 적어도 돼요.", stage: "develop", long: "grow" },
  solution: { name: "결론", badge: "하나 고르기", title: "어떤 아이디어로 할까요?", write: "", stage: "deliver", long: "grow" },
  next: { name: "작게 해 볼 일", badge: "작게 해 볼 일", title: "", write: "", stage: "deliver", long: "grow" }, // 결론 화면 안에서 고른다
};
const chosen = (p: Path, s: QuickGather) => p.branches[s].filter((b) => b.on && !b.head);
const gathers = (s: QuickStep | null): s is QuickGather => s === "pain" || s === "ideas";

/** 짧은 길: 한 화면에서 마인드맵에 생각을 모으고(넓히기) 하나로 고르며(좁히기) 결론까지 간다. 지난 줄을 누르면 다시 할 수 있다. */
export default function Quick({
  idea,
  onBack,
  onStage,
  onMeeting,
  onMap,
  onLong,
}: {
  idea: Idea;
  onBack: () => void;
  onStage: (s: Stage | null) => void;
  onMeeting: (id: number) => void;
  onMap: (mapId: number) => void;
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

  // 고르는 단계는 추천을 바로 받는다. 아이디어 카드는 Cards가 넘길 때마다 받는다
  const ready = step === "problem";
  useEffect(() => {
    if (path?.auto && step && ready && !busy && !asking && !askError && !here?.asked) suggest(step);
  }, [step, !path, busy, ready]); // eslint-disable-line react-hooks/exhaustive-deps

  async function run(save: () => Promise<Path>, after?: () => void) {
    if (busy) return false;
    setBusy(true);
    setError("");
    try {
      const p = await save();
      after?.();
      setPath(p);
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했어요. 다시 해 주세요.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  /** 이 단계를 마친다. 모으는 단계는 글 없이, 모아 둔 것 그대로 */
  const pick = (s: QuickStep, text?: string) =>
    run(
      () => api.quickPick(idea.id, s, text),
      () => {
        go(null);
        window.scrollTo({ top: 0 });
      },
    );

  const back = (
    <button className="link small" onClick={onBack}>
      키우는 주제 목록으로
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
  const order = path.steps.filter((s) => s.used && s.key !== "solution").map((s) => s.key);
  const picked = path.steps.filter((s) => s.used && s.pick && s.key !== step);
  const has = (k: QuickStep) => path.steps.find((s) => s.key === k)?.pick;
  const longStage: JourneyStage = step ? ASK[step].long : "grow";

  return (
    <section>
      <p className="meet-head small muted">{idea.raw_text}</p>
      {step ? (
        <div className="meet-now" aria-live="polite">
          <p className="meet-badge">
            {order.includes(step) ? `${order.indexOf(step) + 1}/${order.length} · ` : ""}
            {ASK[step].badge}
          </p>
          {step !== "ideas" && <h2>{ASK[step].title}</h2>}
          {step === "ideas" ? (
            <>
              <p className="board-item">{has("problem")?.text}</p>
            <Cards
              id={`idea-${idea.id}`}
              cards={path.cards}
              deck={path.deck}
              notes={path.branches.ideas}
              onMore={async (asked) => {
                const p = await api.quickCards(idea.id, asked);
                setPath(p);
                return p.cards;
              }}
              onAdd={(t) => run(() => api.quickAdd(idea.id, "ideas", t))}
              onDrop={(id) => run(() => api.quickDrop(idea.id, id))}
              picked={has("solution")?.text ?? null}
              onPick={(t) =>
                run(
                  async () => {
                    await api.quickPick(idea.id, "ideas");
                    return api.quickPick(idea.id, "solution", t);
                  },
                  () => {
                    go(null);
                    window.scrollTo({ top: 0 });
                  },
                )
              }
              busy={busy}
            />
            </>
          ) : step === "pain" ? (
            <Branches
              key={step}
              step={step}
              centre={idea.raw_text}
              have={path.branches[step]}
              options={here?.options ?? []}
              asking={asking}
              asked={!!here?.asked}
              askError={askError}
              changed={!!here?.pick?.stale}
              busy={busy}
              onAdd={(t) => run(() => api.quickAdd(idea.id, step, t))}
              onWrite={(t) => run(() => api.quickWrite(idea.id, step, t))}
              onChoose={(id, on) => run(() => api.quickChoose(idea.id, id, on))}
              onMore={() => suggest(step, !!here?.asked)}
              onDone={() => pick(step)}
              onMap={path.map_id !== null ? () => onMap(path.map_id!) : undefined}
            />
          ) : step === "solution" ? (
            <div className="meet-options">
              <p className="small muted">모은 것 가운데 하나만 골라요.</p>
              {path.branches.ideas.map((b) => (
                <button key={b.id} className={`choice${here?.pick?.text === b.text ? " on" : ""}`} disabled={busy} onClick={() => pick(step, b.text)}>
                  <span>{b.text}</span>
                </button>
              ))}
              <button className="link small" disabled={busy} onClick={() => go("ideas")}>
                더 떠올려 보기
              </button>
            </div>
          ) : (
            <>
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
            </>
          )}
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
        <Ending
          path={path}
          ideaId={idea.id}
          busy={busy}
          problem={problem}
          onTry={(t) => pick("next", t)}
          onMeeting={onMeeting}
          onDone={() => api.quick(idea.id).then(setPath, () => {})}
        />
      )}

      {picked.length > 0 && (
        <ul className="meet-rows quick-picked">
          {picked.map((s) => (
            <li key={s.key}>
              <div className="meet-line">
                <button className="meet-open" disabled={busy} aria-label={`${ASK[s.key].name} 다시 ${gathers(s.key) ? "모으기" : "고르기"}`} onClick={() => go(s.key)}>
                  <span>
                    <span className="small muted">
                      {ASK[s.key].name}
                      {gathers(s.key) ? ` ${chosen(path, s.key).length}개` : ""}
                    </span>
                    <span className={gathers(s.key) ? "quick-many" : ""}>{gathers(s.key) ? chosen(path, s.key).map((b) => b.text).join(" · ") : s.pick!.text}</span>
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
              if (path.branches.pain.length || has("problem")) await api.quickKeep(idea.id);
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

const SHOWN = 8; // 고르지 않은 가지가 이보다 많으면 접어 둔다

/** 작은 마인드맵. 막 적은 글이 가지로 펼쳐진다. 힘든 점은 필요한 것만 고르고, AI가 낸 가지(점선)는 적은 뒤에 보탠다 */
function Branches(p: {
  step: QuickGather;
  centre: string;
  have: QuickBranch[];
  options: { text: string; why: string; angle: string }[];
  asking: boolean;
  asked: boolean;
  askError: string;
  changed: boolean;
  busy: boolean;
  onWrite: (text: string) => Promise<boolean>;
  onAdd: (text: string) => void;
  onChoose: (id: number, on: boolean) => void;
  onMore: () => void;
  onDone: () => void;
  onMap?: () => void;
}) {
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [all, setAll] = useState(false);
  const [look, setLook] = useSaved<"map" | "list">("map-view", "map"); // 마인드맵 탭과 같이 쓴다
  const leaves = p.have.filter((b) => !b.head);
  const count = leaves.filter((b) => b.on).length;
  const spare = leaves.filter((b) => !b.on).slice(0, SHOWN);
  const shown = all ? leaves : leaves.filter((b) => b.on || spare.includes(b));
  const face = (b: QuickBranch) => (
    <button className={`quick-branch${b.on ? "" : " off"}`} aria-pressed={b.on} disabled={p.busy} onClick={() => p.onChoose(b.id, !b.on)}>
      <span>{b.text}</span>
      <span className="quick-mark" aria-hidden="true">
        {b.on ? "✓" : ""}
      </span>
    </button>
  );
  const leaf = (b: QuickBranch) => <li key={b.id}>{face(b)}</li>;
  const maybe = (o: { text: string; why: string; angle: string }) => (
    <button className="quick-branch maybe" disabled={p.busy} onClick={() => p.onAdd(o.text)}>
      <span>
        <span className="quick-angle">AI{o.angle && ` · ${o.angle}`}</span>
        {o.text}
        {o.why && <span className="choice-hint">{o.why}</span>}
      </span>
      <span className="quick-mark" aria-hidden="true">
        ＋
      </span>
    </button>
  );
  const form = (
    <form
      className="meet-form"
      onSubmit={async (e) => {
        e.preventDefault();
        if (!text.trim()) return;
        setSending(true);
        if (await p.onWrite(text.trim())) setText("");
        setSending(false);
      }}
    >
      <textarea
        rows={leaves.length ? 2 : 5}
        value={text}
        maxLength={3000}
        aria-label={ASK[p.step].title}
        placeholder={leaves.length ? "더 떠오르면 이어서 적어요" : ASK[p.step].write}
        onChange={(e) => setText(e.target.value)}
      />
      {(!leaves.length || text.trim()) && (
        <button className={leaves.length ? "ghost" : "primary wide"} disabled={p.busy || !text.trim()}>
          {sending ? "마인드맵으로 펼치는 중…" : leaves.length ? "가지로 더하기" : "마인드맵으로 펼치기"}
        </button>
      )}
    </form>
  );
  const help = (
    <>
      {p.askError && (
        <p className="error" role="alert">
          {p.askError}
        </p>
      )}
      {p.asking ? (
        <p className="small muted" role="status">
          생각하지 못한 쪽을 찾는 중이에요…
        </p>
      ) : (
        <button className="link small" disabled={p.busy} onClick={p.onMore}>
          {p.asked ? "다른 쪽으로 더 비틀어 보기" : leaves.length ? "놓친 쪽이 있는지 AI에게 물어보기" : "잘 안 떠올라요, AI에게 물어보기"}
        </button>
      )}
    </>
  );
  const heads = p.have.filter((b) => b.head && shown.some((x) => x.under === b.id));
  const around = [
    { id: "centre", parent_id: null, text: p.centre, face: <p className="quick-centre">{p.centre}</p> },
    ...heads.map((h) => ({ id: h.id, parent_id: "centre", text: h.text, face: <b>{h.text}</b> })),
    ...shown.map((b) => ({ id: b.id, parent_id: b.under ?? "centre", text: b.text, face: face(b) })),
    ...p.options.map((o) => ({ id: `ai:${o.text}`, parent_id: "centre", text: o.text, face: maybe(o) })),
  ];
  return (
    <>
      {!leaves.length && form}
      {look === "map" && around.length > 1 ? (
        <>
          {leaves.length > 0 && <p className="small muted">풀어 볼 만한 것만 골라요. 여러 개여도 돼요.</p>}
          <SpreadMap inline nodes={around} node={(n) => n.face} onList={() => setLook("list")} />
          {leaves.length > shown.length && (
            <button className="link small" onClick={() => setAll(true)}>
              {leaves.length - shown.length}개 더 보기
            </button>
          )}
          {leaves.length > 0 && form}
          {help}
        </>
      ) : (
        <div className="quick-map">
          {around.length > 1 && (
            <button className="link small" onClick={() => setLook("map")}>
              맵으로 보기
            </button>
          )}
          {leaves.length > 0 && <p className="small muted">풀어 볼 만한 것만 골라요. 여러 개여도 돼요.</p>}
          <p className="quick-centre">{p.centre}</p>
          <ul>
            {heads.map((h) => (
              <li key={h.id} className="group">
                <b>{h.text}</b>
                <ul>{shown.filter((b) => b.under === h.id).map(leaf)}</ul>
              </li>
            ))}
            {shown.filter((b) => b.under === null).map(leaf)}
            {leaves.length > shown.length && (
              <li>
                <button className="link small" onClick={() => setAll(true)}>
                  {leaves.length - shown.length}개 더 보기
                </button>
              </li>
            )}
            {leaves.length > 0 && <li>{form}</li>}
            {p.options.map((o) => (
              <li key={o.text}>{maybe(o)}</li>
            ))}
            <li>{help}</li>
          </ul>
        </div>
      )}
      {leaves.length > 0 && (
        <>
          {p.changed && <p className="small muted">앞에서 정한 것이나 모은 것이 바뀌었어요. 살펴보고 다시 눌러 주세요.</p>}
          <button className="primary wide quick-done" disabled={p.busy || !count} onClick={p.onDone}>
            {count ? `고른 ${count}개로 문제 정하기` : "하나 이상 골라 주세요"}
          </button>
        </>
      )}
      {p.onMap && leaves.length > 0 && (
        <button className="link small" onClick={p.onMap}>
          마인드맵에서 크게 보기
        </button>
      )}
    </>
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

/** 결론 카드. 고르면 여기서 끝이고, 작은 시험은 하고 싶을 때만 */
function Ending({
  path,
  ideaId,
  busy: saving,
  problem,
  onTry,
  onMeeting,
  onDone,
}: {
  path: Path;
  ideaId: number;
  busy: boolean;
  problem: React.ReactNode;
  onTry: (text: string) => Promise<boolean>;
  onMeeting: (id: number) => void;
  onDone: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [telling, setTelling] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const at = (k: QuickStep) => path.steps.find((s) => s.key === k)?.pick?.text ?? "";
  const text = `[풀 문제] ${at("problem")}\n[결론] ${at("solution")}${at("next") && `\n[작게 해 볼 일] ${at("next")}`}`;
  return (
    <div className="meet-now done">
      <p className="meet-badge">결론이 나왔어요</p>
      <h2>{at("solution")}</h2>
      {at("next") && (
        <p>
          <span className="small muted">작게 해 볼 일</span>
          <br />
          {at("next")}
        </p>
      )}
      {path.meeting_id !== null ? (
        <>
          <p className="small muted">{at("next") ? "결론은 회의의 정한 것에, 해 볼 일은 할 일에 넣었어요." : "회의의 정한 것에 넣었어요."}</p>
          <button className="primary wide" onClick={() => onMeeting(path.meeting_id!)}>
            회의로 돌아가기
          </button>
        </>
      ) : !at("next") ? null : path.mission_id === null ? (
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
      {!at("next") && <TrialLink id={`idea-${ideaId}`} conclusion={at("solution")} auto={path.auto} busy={saving} load={(asked) => api.quickTrial(ideaId, asked)} onPick={onTry} />}
      {problem}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
