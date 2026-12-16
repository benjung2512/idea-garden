import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { Answer, Choice, Focus, Loading, StuckScreen } from "../components/Focus";
import { looksStuck } from "../components/StuckHelp";
import Scale from "../components/Scale";
import type { Card, Cluster, Definition, DefinitionDraft, EvalRow, FiveWhys, Question } from "../types";
import { DEFINE_TOOLS } from "../stuck";

const MAX_WHYS = 5;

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
  | { s: "lost"; root: string }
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
  const [screen, setScreen] = useState<Screen>(initialCluster.statement?.trim() ? { s: "whys" } : { s: "statement" });
  const [form, setForm] = useState<DefinitionDraft>({ who: "", need: "", insight: "", hmw_text: "", draft_log_id: null });
  const [version, setVersion] = useState(0);
  /** 본질 찾기에서 사용자가 고르거나 적은 것 (문제 정의 칸에 그대로 이어 붙인다) */
  const [essence, setEssence] = useState<{ root: string; lost: string } | null>(null);

  useEffect(() => {
    api.definition(cluster.id).then((d) => {
      setVersion(d.latest?.version ?? 0);
      if (d.latest) {
        const { who, need, insight, hmw_text } = d.latest;
        setForm({ who, need, insight, hmw_text, draft_log_id: null });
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
  const kicker = `정의 · ${cluster.name}`;

  if (screen.s === "stuck") {
    const from = screen.from;
    return (
      <StuckScreen
        kicker={kicker}
        onClose={() => setScreen(from)}
        tools={[
          ...(from.s === "whys" || from.s === "missing"
            ? [
                { key: "paradox", label: "같은 질문만 맴돌아요 → 역설 질문 하나", onPick: () => setScreen({ s: "paradox", from }) },
                { key: "enough", label: "이 정도면 충분해요 → 본질 찾기", onPick: () => setScreen({ s: "root" }) },
              ]
            : DEFINE_TOOLS({ whys: () => setScreen({ s: "whys" }), eval: () => setScreen({ s: "eval", from }), draft })),
        ]}
      />
    );
  }
  if (screen.s === "paradox") return <ParadoxFocus cluster={cluster} kicker={kicker} onDone={() => setScreen(screen.from)} />;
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
              건너뛰고 문제 정의 쓰기
            </button>
          </>
        }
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
        <Choice hint="이게 본질에 가까워요" onClick={() => setScreen({ s: "lost", root: screen.root })}>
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
            setScreen({ s: "check", root: `${screen.root}, 그리고 ${t}` });
          }}
        />
      </Focus>
    );

  if (screen.s === "lost")
    return (
      <Focus
        kicker={`${kicker} · 본질 찾기 3/3`}
        title="이 원인 때문에 사람들이 정말 잃고 있는 것은 무엇인가요?"
        sub={`원인: ${screen.root} · 시간, 돈, 마음 편함, 관계, 자신감처럼 방법이 아닌 것으로`}
        links={
          <button className="link small" onClick={() => setScreen({ s: "check", root: screen.root })}>
            이전
          </button>
        }
      >
        <Answer
          placeholder="잃고 있는 것"
          button="문제 정의 쓰러 가기"
          onSubmit={(lost) => {
            setEssence({ root: screen.root, lost });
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
        kicker={`${kicker} · 문제 정의 ${screen.i + 1}/${FIELDS.length}`}
        title={f.title}
        sub={
          f.key === "need" && essence ? (
            <>본질 찾기에서 적은, 사람들이 잃고 있는 것: <b>{essence.lost}</b></>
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
          button={last ? `문제 정의 저장 (v${version + 1})` : "다음"}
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
      title="🌿 문제 정의를 저장했어요"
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
        해결책 찾으러 가기
      </button>
    </Focus>
  );
}

/** 5 Whys: 질문 한 장. 바로 앞 답을 함께 보여 준다. */
function WhysFocus({
  cluster,
  kicker,
  extraLinks,
  onStuck,
  onDone,
}: {
  cluster: Cluster;
  kicker: string;
  extraLinks: React.ReactNode;
  onStuck: () => void;
  onDone: () => void;
}) {
  const [state, setState] = useState<FiveWhys | null>(null);
  const [error, setError] = useState("");
  const inFlight = useRef(false);

  async function next() {
    if (inFlight.current) return;
    inFlight.current = true;
    setError("");
    try {
      setState(await api.fiveWhysNext(cluster.id));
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
  return (
    <Focus
      kicker={`${kicker} · 왜 ${answered.length + 1}/${MAX_WHYS}`}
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
        key={q.id}
        button="답하기"
        onSubmit={async (text) => {
          if (looksStuck(text)) return onStuck();
          await api.answer(q.id, text);
          if (answered.length + 1 >= MAX_WHYS) setState(await api.fiveWhys(cluster.id));
          else await next();
        }}
      />
    </Focus>
  );
}

/** 역설 질문 한 장 (막혔을 때 도구) */
function ParadoxFocus({ cluster, kicker, onDone }: { cluster: Cluster; kicker: string; onDone: () => void }) {
  const [q, setQ] = useState<Question | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.paradoxAsk(cluster.id).then(setQ, (e) => setError(e instanceof ApiError ? e.message : "질문을 가져오지 못했어요"));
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
 */
function RootPick({
  cluster,
  kicker,
  extraLinks,
  onPick,
}: {
  cluster: Cluster;
  kicker: string;
  extraLinks: React.ReactNode;
  onPick: (root: string) => void;
}) {
  const [answers, setAnswers] = useState<string[] | null>(null);
  const [picked, setPicked] = useState<number[]>([]);
  const [merging, setMerging] = useState(false);
  useEffect(() => {
    api.fiveWhys(cluster.id).then((s) => setAnswers(s.history.map((q) => q.answer_text ?? "").filter(Boolean)));
  }, [cluster.id]);
  if (!answers) return <Loading />;
  const chosen = [...picked].sort((a, b) => a - b).map((i) => answers[i]);

  if (merging)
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
        <Answer initial={chosen.join(", 그리고 ")} placeholder="합친 원인 한 문장" button="이 원인으로 보기" onSubmit={(t) => onPick(t)} />
      </Focus>
    );

  return (
    <Focus
      kicker={kicker}
      title={answers.length ? "적은 답 중에 \"이게 진짜 원인이다\" 싶은 것을 고르세요" : "이 불편함의 진짜 원인은 무엇일까요?"}
      sub={answers.length ? "가장 깊은 답이 아니어도 괜찮아요. 여러 개를 고르면 하나로 합쳐요." : cluster.statement ?? undefined}
      links={extraLinks}
    >
      {answers.map((a, i) => (
        <Choice
          key={i}
          on={picked.includes(i)}
          hint={`왜 ${i + 1}${picked.includes(i) ? " · 골랐어요" : ""}`}
          onClick={() => setPicked((xs) => (xs.includes(i) ? xs.filter((x) => x !== i) : [...xs, i]))}
        >
          {a}
        </Choice>
      ))}
      {answers.length > 0 && (
        <button
          className="primary wide"
          disabled={!picked.length}
          onClick={() => (picked.length === 1 ? onPick(chosen[0]) : setMerging(true))}
        >
          {picked.length > 1 ? `${picked.length}개 합치기` : "이 원인으로 보기"}
        </button>
      )}
      {answers.length === 0 && <Answer placeholder="진짜 원인" button="다음" onSubmit={(t) => onPick(t)} />}
    </Focus>
  );
}
