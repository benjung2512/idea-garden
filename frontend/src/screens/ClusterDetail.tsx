import { useEffect, useRef, useState } from "react";
import { useSaved } from "../resume";
import { api, ApiError } from "../api";
import { Answer, Choice, Focus, Loading, StuckScreen } from "../components/Focus";
import { looksStuck } from "../components/StuckHelp";
import Scale from "../components/Scale";
import Unstick from "../components/Unstick";
import type { Card, Cluster, Definition, DefinitionDraft, EvalRow, FiveWhys, Question, WhysSignal } from "../types";
import { UNSTICK } from "../stuck";

const MAX_WHYS = 5;

/** 고른 원인 여러 개를 한 문장으로: 문장 기호를 덜어 내고 "그리고"로 잇는다 (사용자가 고쳐 쓴다) */
const joinCauses = (parts: string[]) =>
  parts
    .map((p) => p.replace(/[.,!?;:"'“”‘’…·~]/g, "").replace(/\s+/g, " ").trim())
    .filter(Boolean)
    .join(" 그리고 ");

/** 본질 찾기에서 고르고 적은 것: 다시 고르기를 해도 남아 있다 */
interface RootState {
  picked: string[]; // 고른 원인 (답 문장 그대로)
  extras: string[]; // "그래도 남는 불편함"에서 더 적은 원인
  merged: string; // 합친 문장 (마지막으로 적은 것)
  mergedKey: string; // 그 문장을 합칠 때 고른 원인들
  pain: string; // 페인 포인트
}
type Field = "who" | "need" | "insight" | "hmw_text";
const FIELDS: { key: Field; title: string; placeholder: string; hint?: string }[] = [
  {
    key: "who",
    title: "누구의 문제인가요? 구체적으로 적어 주세요",
    placeholder: "예: 와인을 몇 번 사 본 적 없는 20대 직장인",
    hint: "\"사람들\", \"대학생\"처럼 넓게 말고, 나이·하는 일·이 문제를 겪는 때까지 떠오르게요. 한 사람을 떠올려도 좋아요.",
  },
  { key: "need", title: "그 사람은 무엇을 원하나요?", placeholder: "앱이나 방법 말고, 바라는 상태" },
  { key: "insight", title: "무엇이 그걸 막고 있나요?", placeholder: "5 Whys에서 가장 깊이 내려간 답" },
  { key: "hmw_text", title: "\"어떻게 하면 ~할 수 있을까?\"로 바꿔 보세요", placeholder: "어떻게 하면 …할 수 있을까?" },
];

type Screen =
  | { s: "statement" }
  | { s: "whys" }
  | { s: "root" }
  | { s: "check"; root: string }
  | { s: "missing"; root: string }
  | { s: "pain"; root: string }
  | { s: "field"; i: number }
  | { s: "stuck"; from: Screen }
  | { s: "paradox"; from: Screen }
  | { s: "eval"; from: Screen }
  | { s: "saved" };

/** 묶음 하나 파고들기: 5 Whys 한 장씩 → 문제 정의 칸 하나씩. 다른 도구는 "막혔어요" 뒤에. */
export default function ClusterDetail({
  cluster: initialCluster,
  cards,
  onBack,
  onGoGrow,
}: {
  cluster: Cluster;
  cards: Card[];
  onBack: () => void;
  onGoGrow: () => void;
}) {
  const [cluster, setCluster] = useState<Cluster>(initialCluster);
  // 묶음 문장이 없으면 5 Whys의 출발점이 될 한 문장부터 묻는다
  // 파고들던 화면·적던 칸·본질 찾기에서 고른 것은 기기에 남겨, 다시 열면 그 자리에서 이어 간다
  const k = `cluster-${initialCluster.id}`;
  const [screen, setScreen] = useSaved<Screen>(`${k}-screen`, initialCluster.statement?.trim() ? { s: "whys" } : { s: "statement" });
  const [form, setForm] = useSaved<DefinitionDraft>(`${k}-form`, { who: "", need: "", insight: "", hmw_text: "", draft_log_id: null });
  const [version, setVersion] = useState(0);
  /** 본질 찾기에서 사용자가 고르거나 적은 것 (문제 정의 칸에 그대로 이어 붙인다) */
  const [essence, setEssence] = useSaved<{ root: string; pain: string } | null>(`${k}-essence`, null);
  const [roots, setRoots] = useSaved<RootState>(`${k}-roots`, { picked: [], extras: [], merged: "", mergedKey: "", pain: "" });
  useEffect(() => {
    api.definition(cluster.id).then((d) => {
      setVersion(d.latest?.version ?? 0);
      if (d.latest) {
        const { who, need, insight, hmw_text } = d.latest;
        // 저장 전에 적던 칸이 있으면 그것을 살린다
        setForm((f) => (f.who || f.need || f.insight || f.hmw_text ? f : { who, need, insight, hmw_text, draft_log_id: null }));
      }
    });
  }, [cluster.id]);

  async function draft() {
    try {
      setForm(await api.definitionDraft(cluster.id));
      setScreen({ s: "field", i: 0 });
    } catch {
      setScreen({ s: "field", i: 0 });
    }
  }

  const back = (
    <button className="link small" onClick={onBack}>
      ← 묶음으로
    </button>
  );
  const kicker = `문제 정하기 · ${cluster.name}`;

  if (screen.s === "stuck") {
    const from = screen.from;
    if (from.s === "field") {
      const f = FIELDS[from.i];
      return (
        <Unstick
          kicker={`${kicker} · 쉽게 묻기`}
          stuck={f.title}
          fixed={UNSTICK[f.key]}
          load={() => api.unstickField(cluster.id, { field: f.key, who: form.who, need: form.need, insight: form.insight })}
          initial={form[f.key]}
          button="칸에 옮기기"
          onAnswer={(t) => {
            setForm({ ...form, [f.key]: t });
            setScreen(from);
          }}
          links={
            <>
              <button className="link small" onClick={() => setScreen(from)}>
                돌아가기
              </button>
              <button className="link small" onClick={() => setScreen({ s: "whys" })}>
                5 Whys로 이유 찾기
              </button>
              <button className="link small" onClick={() => setScreen({ s: "eval", from })}>
                기준으로 점수 매기기
              </button>
              <button className="link small" onClick={draft}>
                신선의 초안 보기
              </button>
            </>
          }
        />
      );
    }
    return (
      <StuckScreen
        kicker={kicker}
        onClose={() => setScreen(from)}
        tools={[
          { key: "paradox", label: "같은 질문만 맴돌아요 → 역설 질문 하나", onPick: () => setScreen({ s: "paradox", from }) },
          { key: "enough", label: "이 정도면 충분해요 → 본질 찾기", onPick: () => setScreen({ s: "root" }) },
        ]}
      />
    );
  }
  if (screen.s === "paradox")
    return (
      <ParadoxFocus
        cluster={cluster}
        kicker={kicker}
        root={"root" in screen.from ? screen.from.root : undefined}
        onDone={() => setScreen(screen.from)}
      />
    );
  if (screen.s === "eval") return <EvalFocus cluster={cluster} kicker={kicker} onDone={() => setScreen(screen.from)} />;

  if (screen.s === "statement")
    return (
      <Focus
        kicker={`${kicker} · 왜 0/${MAX_WHYS}`}
        title="이 카드들에서 가장 불편한 점을 한 문장으로 적어 볼래요?"
        sub="누가, 어떤 상황에서, 무엇이 불편한지. 이 문장에서 첫 번째 “왜”가 시작돼요."
        links={back}
      >
        <ul className="plain-list">
          {cards.map((c) => (
            <li key={c.id}>{c.text}</li>
          ))}
        </ul>
        <Answer
          initial={cluster.statement ?? ""}
          placeholder="예: 와인을 고를 때 물어보기가 부담스럽다"
          button="이 문장에서 시작하기"
          onSubmit={async (t) => {
            setCluster(await api.updateCluster(cluster.id, { statement: t }));
            setScreen({ s: "whys" });
          }}
        />
      </Focus>
    );

  if (screen.s === "whys")
    return (
      <WhysFocus
        cluster={cluster}
        kicker={kicker}
        extraLinks={back}
        onStuck={() => setScreen({ s: "stuck", from: { s: "whys" } })}
        onDone={() => setScreen({ s: "root" })}
        onCandidate={(root, go) => {
          // 원인 후보는 본질 찾기에서도 골라 둔 채로 보이게 한다 (사용자가 언제든 바꿀 수 있다)
          setRoots((r) => (r.picked.includes(root) ? r : { ...r, picked: [...r.picked, root] }));
          setScreen(go === "check" ? { s: "check", root } : { s: "root" });
        }}
      />
    );

  if (screen.s === "root")
    return (
      <RootPick
        cluster={cluster}
        kicker={`${kicker} · 본질 찾기 1/3`}
        extraLinks={
          <>
            <button className="link small" onClick={() => setScreen({ s: "whys" })}>
              5 Whys로 돌아가기
            </button>
            <button className="link small" onClick={() => setScreen({ s: "field", i: 0 })}>
              건너뛰고 풀 문제 쓰기
            </button>
          </>
        }
        state={roots}
        onState={setRoots}
        onPick={(root) => setScreen({ s: "check", root })}
      />
    );

  if (screen.s === "check")
    return (
      <Focus
        kicker={`${kicker} · 본질 찾기 2/3`}
        title="이 원인이 사라진다면, 처음 불편함도 사라질까요?"
        sub={
          <>
            원인: <b>{screen.root}</b>
            <br />
            처음 불편함: {cluster.statement || cluster.name}
          </>
        }
        links={
          <button className="link small" onClick={() => setScreen({ s: "root" })}>
            다시 고르기
          </button>
        }
      >
        <Choice hint="이게 본질에 가까워요" onClick={() => setScreen({ s: "pain", root: screen.root })}>
          대부분 사라져요
        </Choice>
        <Choice hint="빠진 원인을 하나 더 찾아봐요" onClick={() => setScreen({ s: "missing", root: screen.root })}>
          일부만 사라져요
        </Choice>
        <Choice hint="더 아래에 다른 원인이 있어요" onClick={() => setScreen({ s: "missing", root: screen.root })}>
          그대로 남아요
        </Choice>
      </Focus>
    );

  if (screen.s === "missing")
    return (
      <Focus
        kicker={`${kicker} · 본질 찾기 2/3`}
        title="그래도 남는 불편함은 무엇 때문일까요?"
        sub={`지금 고른 원인: ${screen.root}`}
        links={
          <>
            <button className="link small" onClick={() => setScreen({ s: "stuck", from: screen })}>
              막혔어요
            </button>
            <button className="link small" onClick={() => setScreen({ s: "root" })}>
              다시 고르기
            </button>
          </>
        }
      >
        <Answer
          placeholder="빠져 있던 원인"
          button="이 원인으로 다시 보기"
          onSubmit={(t) => {
            if (looksStuck(t)) return setScreen({ s: "stuck", from: screen });
            // 더 적은 원인은 다시 고르기 화면에도 남겨 두고, 고른 것으로 표시한다
            setRoots((r) => ({ ...r, extras: [...r.extras, t], picked: [...r.picked, t] }));
            setScreen({ s: "check", root: joinCauses([screen.root, t]) });
          }}
        />
      </Focus>
    );

  if (screen.s === "pain")
    return (
      <Focus
        kicker={`${kicker} · 본질 찾기 3/3`}
        title="이 원인 때문에 사람들이 가장 괴로운 순간은 언제인가요?"
        sub={
          <>
            원인: {screen.root}
            <br />
            이런 순간을 페인 포인트(pain point)라고 해요. 짜증이 나거나, 시간·돈을 버리거나, 결국 포기하게 되는 바로 그 장면이에요.
          </>
        }
        links={
          <button className="link small" onClick={() => setScreen({ s: "check", root: screen.root })}>
            이전
          </button>
        }
      >
        <Answer
          initial={roots.pain}
          placeholder="예: 매장에서 직원과 눈이 마주쳤는데 뭘 물어야 할지 몰라 그냥 나오는 순간"
          button="풀 문제 쓰러 가기"
          onSubmit={(pain) => {
            setRoots((r) => ({ ...r, pain }));
            setEssence({ root: screen.root, pain });
            // 빈 칸이면 사용자가 고른 원인을 "막고 있는 것" 칸에 미리 넣는다 (사용자 말 그대로)
            setForm((f) => ({ ...f, insight: f.insight || screen.root }));
            setScreen({ s: "field", i: 0 });
          }}
        />
      </Focus>
    );

  if (screen.s === "field") {
    const f = FIELDS[screen.i];
    const last = screen.i === FIELDS.length - 1;
    return (
      <Focus
        kicker={`${kicker} · 풀 문제 ${screen.i + 1}/${FIELDS.length}`}
        title={f.title}
        sub={
          f.key === "need" && essence ? (
            <>본질 찾기에서 적은 페인 포인트: <b>{essence.pain}</b></>
          ) : f.key === "insight" && essence ? (
            <>본질 찾기에서 고른 원인: <b>{essence.root}</b></>
          ) : f.hint ? (
            f.hint
          ) : screen.i > 0 ? (
            <>
              {form.who && <b>{form.who}</b>}
              {form.need && <>는 {form.need}을(를) 원하지만</>}
              {form.insight && <>, {form.insight}</>}
            </>
          ) : undefined
        }
        links={
          <>
            <button className="link small" onClick={() => setScreen({ s: "stuck", from: screen })}>
              막혔어요
            </button>
            {screen.i > 0 && (
              <button className="link small" onClick={() => setScreen({ s: "field", i: screen.i - 1 })}>
                이전 칸
              </button>
            )}
            {back}
          </>
        }
      >
        <Answer
          key={`${f.key}-${form.draft_log_id ?? 0}`}
          initial={form[f.key]}
          placeholder={f.placeholder}
          button={last ? `풀 문제 저장 (v${version + 1})` : "다음"}
          onSubmit={async (text) => {
            if (looksStuck(text)) {
              setScreen({ s: "stuck", from: screen });
              return;
            }
            const next = { ...form, [f.key]: text };
            setForm(next);
            if (!last) {
              setScreen({ s: "field", i: screen.i + 1 });
              return;
            }
            const d: Definition = await api.saveDefinition(cluster.id, next);
            setVersion(d.version);
            setScreen({ s: "saved" });
          }}
        />
      </Focus>
    );
  }

  return (
    <Focus
      kicker={kicker}
      title="🌿 풀 문제를 저장했어요"
      sub={form.hmw_text}
      links={
        <>
          <button className="link small" onClick={() => setScreen({ s: "field", i: 0 })}>
            다시 고치기
          </button>
          {back}
        </>
      }
    >
      <button className="primary wide" onClick={onGoGrow}>
        아이디어 찾으러 가기
      </button>
    </Focus>
  );
}

/** 5 Whys: 질문 한 장. 바로 앞 답을 함께 보여 준다.
 *
 * 답을 저장하기 전에 경량 모델이 살핀다 (POST /fivewhys/check). 신호가 있으면 다음 "왜"를 바로 묻지 않고
 * - 막힌 답(모르겠다·아주 짧은 답·앞 답 반복): "여기서 멈출까요, 다른 쪽에서 볼까요?"
 * - 본성·사회 구조 수준 답: 바로 윗단계 답을 원인 후보로 보여 준다.
 * 어느 쪽이든 고르는 건 사용자다 ("이 답 그대로 계속"도 늘 있다).
 */
function WhysFocus({
  cluster,
  kicker,
  extraLinks,
  onStuck,
  onDone,
  onCandidate,
}: {
  cluster: Cluster;
  kicker: string;
  extraLinks: React.ReactNode;
  onStuck: () => void;
  onDone: () => void;
  /** 원인 후보로 본질 찾기: "check"면 그 원인으로 바로, "pick"이면 고르는 화면에서 */
  onCandidate: (root: string, go: "check" | "pick") => void;
}) {
  const [state, setState] = useState<FiveWhys | null>(null);
  const [error, setError] = useState("");
  /** 살피기에서 신호가 나온 답 (아직 저장하지 않음) */
  const [held, setHeld] = useState<{ text: string; signal: WhysSignal } | null>(null);
  /** "답 다시 쓰기"로 돌아왔을 때 입력칸에 남겨 둘 답 */
  const [draft, setDraft] = useState("");
  const inFlight = useRef(false);

  async function next(angle: "same" | "other" = "same") {
    if (inFlight.current) return;
    inFlight.current = true;
    setError("");
    try {
      setState(await api.fiveWhysNext(cluster.id, angle));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "질문을 가져오지 못했어요");
    } finally {
      inFlight.current = false;
    }
  }

  useEffect(() => {
    api.fiveWhys(cluster.id).then((s) => {
      setState(s);
      if (!s.done && !s.question) next();
    });
  }, [cluster.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const answered = state?.history.filter((q) => q.answer_text) ?? [];
  const prev = answered[answered.length - 1]?.answer_text ?? cluster.statement;

  /** 답을 저장하고, 마지막 "왜"였으면 끝 상태로, 아니면 다음 질문으로 (go_on=false면 다음 질문은 묻지 않음) */
  async function save(q: Question, text: string, goOn = true) {
    setDraft("");
    await api.answer(q.id, text);
    if (!goOn || answered.length + 1 >= MAX_WHYS) setState(await api.fiveWhys(cluster.id));
    else await next();
  }

  if (error) return <Focus kicker={kicker} title="질문을 가져오지 못했어요" sub={error} links={extraLinks} />;
  if (!state) return <Loading />;
  if (state.done)
    return (
      <Focus kicker={kicker} title={"🌳 다섯 번의 \"왜\"를 지났어요"} sub={`가장 깊은 답: ${prev}`} links={extraLinks}>
        <button className="primary wide" onClick={onDone}>
          본질 찾기
        </button>
      </Focus>
    );
  if (!state.question) return <Loading />;
  const q: Question = state.question;
  const step = `${kicker} · 왜 ${answered.length + 1}/${MAX_WHYS}`;
  const rewrite = (text: string) => {
    setDraft(text);
    setHeld(null);
  };

  if (held?.signal.kind === "stuck") {
    const { text, signal } = held;
    const why =
      signal.reason === "repeat"
        ? `앞에서 적은 “${signal.similar_to}”와 거의 같은 답이에요.`
        : signal.reason === "short"
          ? "답이 아주 짧아요. 이 질문에서 막힌 걸 수도 있어요."
          : "이 질문에서 답이 잘 떠오르지 않나 봐요.";
    return (
      <Focus kicker={step} title="여기서 멈출까요, 다른 쪽에서 볼까요?" sub={why} links={extraLinks}>
        {answered.length > 0 && (
          <Choice hint="지금까지 적은 답에서 진짜 원인 고르기" onClick={onDone}>
            여기서 멈추기
          </Choice>
        )}
        <Choice
          hint="이 질문은 넘기고, 다른 사람·다른 때에서 다시 물어요"
          onClick={async () => {
            setHeld(null);
            setDraft("");
            await next("other");
          }}
        >
          다른 쪽에서 보기
        </Choice>
        <Choice
          hint={`“${text}”`}
          onClick={async () => {
            setHeld(null);
            await save(q, text);
          }}
        >
          이 답 그대로 계속
        </Choice>
        <button className="link small" onClick={() => rewrite(text)}>
          답 다시 쓰기
        </button>
      </Focus>
    );
  }

  if (held?.signal.kind === "bedrock") {
    const { text, signal } = held;
    const above = signal.candidate;
    const level = signal.reason === "society" ? "사회 구조" : "사람의 본성";
    return (
      <Focus
        kicker={step}
        title={above ? "여기서 멈추고, 바로 윗단계를 원인으로 볼까요?" : "여기서 멈추고 본질 찾기로 갈까요?"}
        sub={`“${text}”는 ${level}에 가까운 답이라, 더 물어도 바꿀 수 있는 원인이 나오기 어려워요.`}
        links={extraLinks}
      >
        {above && (
          <div className="focus-hint">
            <span>
              원인 후보 · 왜 {answered.length}: <b>{above}</b>
            </span>
          </div>
        )}
        {above ? (
          <>
            <Choice
              hint="방금 답도 기록으로 남겨요"
              onClick={async () => {
                await save(q, text, false);
                onCandidate(above, "check");
              }}
            >
              이걸 원인으로 보기
            </Choice>
            <Choice
              hint="적은 답 중에서 직접 고르기"
              onClick={async () => {
                await save(q, text, false);
                onCandidate(above, "pick");
              }}
            >
              다른 답에서 고르기
            </Choice>
          </>
        ) : (
          <Choice
            hint="방금 답도 기록으로 남겨요"
            onClick={async () => {
              await save(q, text, false);
              onDone();
            }}
          >
            여기서 멈추기
          </Choice>
        )}
        <Choice
          hint="그래도 다음 “왜”를 물어요"
          onClick={async () => {
            setHeld(null);
            await save(q, text);
          }}
        >
          더 물어보기
        </Choice>
        <button className="link small" onClick={() => rewrite(text)}>
          답 다시 쓰기
        </button>
      </Focus>
    );
  }

  return (
    <Focus
      kicker={step}
      title={q.question_text}
      sub={prev ? (answered.length ? `방금 적은 답: ${prev}` : `묶음: ${prev}`) : undefined}
      links={
        <>
          <button className="link small" onClick={onStuck}>
            막혔어요
          </button>
          {answered.length > 0 && (
            <button className="link small" onClick={onDone}>
              이 정도면 충분해요 → 본질 찾기
            </button>
          )}
          {extraLinks}
        </>
      }
    >
      <Answer
        key={`${q.id}-${draft}`}
        initial={draft}
        button="답하기"
        onSubmit={async (text) => {
          // 살피기가 안 되면(네트워크 등) 그냥 저장하고 넘어간다
          const signal = await api.fiveWhysCheck(cluster.id, text).then((r) => r.signal, () => null);
          if (signal) return setHeld({ text, signal });
          await save(q, text);
        }}
      />
    </Focus>
  );
}

function ParadoxFocus({ cluster, kicker, root, onDone }: { cluster: Cluster; kicker: string; root?: string; onDone: () => void }) {
  const [q, setQ] = useState<Question | null>(null);
  const [recent, setRecent] = useState<{ q: string; a: string }[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    api.paradoxAsk(cluster.id).then(setQ, (e) => setError(e instanceof ApiError ? e.message : "질문을 가져오지 못했어요"));
    api.fiveWhys(cluster.id).then(
      (s) => setRecent(s.history.filter((h) => h.answer_text).slice(-2).map((h) => ({ q: h.question_text, a: h.answer_text! }))),
      () => setRecent([]),
    );
  }, [cluster.id]);
  if (error) return <Focus kicker={kicker} title="질문을 가져오지 못했어요" sub={error} links={<button className="link small" onClick={onDone}>돌아가기</button>} />;
  if (!q) return <Loading />;
  return (
    <Focus
      kicker={`${kicker} · 역설 질문`}
      title={q.question_text}
      links={
        <button className="link small" onClick={onDone}>
          돌아가기
        </button>
      }
    >
      <div className="recap">
        <p className="muted small">지금까지 나눈 이야기</p>
        {(cluster.statement || cluster.name) && (
          <p>
            처음 불편함: <b>{cluster.statement || cluster.name}</b>
          </p>
        )}
        {recent.map((r, i) => (
          <p key={i} className="small">
            {r.q}
            <br />
            <span className="muted">내 답: </span>
            {r.a}
          </p>
        ))}
        {root && (
          <p className="small">
            지금 보고 있던 원인: <b>{root}</b>
          </p>
        )}
      </div>
      <Answer
        button="답하고 돌아가기"
        onSubmit={async (text) => {
          await api.answer(q.id, text);
          onDone();
        }}
      />
    </Focus>
  );
}

/** 평가 기준: 기준 하나에 한 화면. 다 매긴 뒤 원하면 신선의 의견. */
function EvalFocus({ cluster, kicker, onDone }: { cluster: Cluster; kicker: string; onDone: () => void }) {
  const [rows, setRows] = useState<EvalRow[]>([]);
  const [i, setI] = useState(0);
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    api.evaluation(cluster.id).then(setRows);
  }, [cluster.id]);
  if (!rows.length) return <Loading />;
  if (i < rows.length) {
    const r = rows[i];
    return (
      <Focus
        kicker={`${kicker} · 평가 ${i + 1}/${rows.length}`}
        title={`${r.label}: 1~5점이면 몇 점인가요?`}
        links={
          <button className="link small" onClick={onDone}>
            돌아가기
          </button>
        }
      >
        <Scale
          value={r.user_score}
          onChange={async (v) => {
            setRows(await api.setEvaluation(cluster.id, { [r.criterion]: v }));
            setI(i + 1);
          }}
        />
      </Focus>
    );
  }
  const hasAi = rows.some((r) => r.ai_score);
  return (
    <Focus
      kicker={`${kicker} · 평가`}
      title="다 매겼어요"
      links={
        <button className="link small" onClick={onDone}>
          돌아가기
        </button>
      }
    >
      <ul className="plain-list">
        {rows.map((r) => (
          <li key={r.criterion}>
            {r.label} {r.user_score}점
            {r.ai_score && (
              <span className="muted small">
                {" "}
                · 🧙 {r.ai_score}점, {r.ai_reason}
              </span>
            )}
          </li>
        ))}
      </ul>
      {!hasAi && (
        <Choice
          onClick={async () => {
            setLoading(true);
            try {
              setRows(await api.aiEvaluation(cluster.id));
            } finally {
              setLoading(false);
            }
          }}
        >
          {loading ? "신선이 살펴보는 중…" : "신선의 의견도 볼래요"}
        </Choice>
      )}
      <button className="primary wide" onClick={onDone}>
        돌아가기
      </button>
    </Focus>
  );
}

/**
 * 본질 찾기 1: 5 Whys에서 직접 적은 답 중 "이게 진짜 원인" 을 사용자가 고른다 (AI는 고르지 않는다).
 * 여러 개를 고르면 한 문장으로 합쳐 적는 화면이 이어진다.
 * 고른 것·더 적은 원인·합친 문장은 부모가 들고 있어서 "다시 고르기" 를 해도 사라지지 않는다.
 */
function RootPick({
  cluster,
  kicker,
  extraLinks,
  state,
  onState,
  onPick,
}: {
  cluster: Cluster;
  kicker: string;
  extraLinks: React.ReactNode;
  state: RootState;
  onState: (fn: (s: RootState) => RootState) => void;
  onPick: (root: string) => void;
}) {
  const [answers, setAnswers] = useState<string[] | null>(null);
  const [merging, setMerging] = useState(false);
  useEffect(() => {
    api.fiveWhys(cluster.id).then((s) => setAnswers(s.history.map((q) => q.answer_text ?? "").filter(Boolean)));
  }, [cluster.id]);
  if (!answers) return <Loading />;
  const options = [
    ...answers.map((text, i) => ({ text, label: `왜 ${i + 1}` })),
    ...state.extras.filter((t) => !answers.includes(t)).map((text) => ({ text, label: "내가 더 적은 원인" })),
  ];
  const picked = state.picked.filter((t) => options.some((o) => o.text === t));
  const chosen = options.filter((o) => picked.includes(o.text)).map((o) => o.text);
  const toggle = (t: string) =>
    onState((s) => ({ ...s, picked: s.picked.includes(t) ? s.picked.filter((x) => x !== t) : [...s.picked, t] }));

  if (merging) {
    const auto = joinCauses(chosen);
    const key = chosen.join("\n");
    const prev = state.mergedKey === key ? state.merged : "";
    return (
      <Focus
        kicker={`${kicker} · 원인 합치기`}
        title="고른 원인들을 하나로 합쳐 적어 볼래요?"
        sub="겹치는 말은 덜어 내고, 둘을 잇는 말(그래서, 게다가, 때문에)을 넣어 보세요."
        links={
          <button className="link small" onClick={() => setMerging(false)}>
            다시 고르기
          </button>
        }
      >
        <ul className="plain-list">
          {chosen.map((a, i) => (
            <li key={i}>{a}</li>
          ))}
        </ul>
        <Answer
          key={prev ? "prev" : "auto"}
          initial={prev || auto}
          placeholder="합친 원인 한 문장"
          button="이 원인으로 보기"
          onSubmit={(t) => {
            onState((s) => ({ ...s, merged: t, mergedKey: key }));
            onPick(t);
          }}
        />
        {prev && prev !== auto && (
          <button className="link small" onClick={() => onState((s) => ({ ...s, merged: "", mergedKey: "" }))}>
            지난번에 쓴 문장 말고 새로 합치기
          </button>
        )}
      </Focus>
    );
  }

  return (
    <Focus
      kicker={kicker}
      title={options.length ? "적은 답 중에 “이게 진짜 원인이다” 싶은 것을 고르세요" : "이 불편함의 진짜 원인은 무엇일까요?"}
      sub={
        options.length
          ? picked.length
            ? "전에 고른 것은 그대로 남아 있어요. 여러 개를 고르면 하나로 합쳐요."
            : "가장 깊은 답이 아니어도 괜찮아요. 여러 개를 고르면 하나로 합쳐요."
          : cluster.statement ?? undefined
      }
      links={extraLinks}
    >
      {options.map((o) => (
        <Choice
          key={o.text}
          on={picked.includes(o.text)}
          hint={`${o.label}${picked.includes(o.text) ? " · 골랐어요" : ""}`}
          onClick={() => toggle(o.text)}
        >
          {o.text}
        </Choice>
      ))}
      {options.length > 0 && (
        <button
          className="primary wide"
          disabled={!picked.length}
          onClick={() => (chosen.length === 1 ? onPick(chosen[0]) : setMerging(true))}
        >
          {chosen.length > 1 ? `${chosen.length}개 합치기` : "이 원인으로 보기"}
        </button>
      )}
      {options.length === 0 && <Answer placeholder="진짜 원인" button="다음" onSubmit={(t) => onPick(t)} />}
    </Focus>
  );
}
