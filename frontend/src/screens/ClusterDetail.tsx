import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { Answer, Choice, Focus, Loading, StuckScreen } from "../components/Focus";
import { looksStuck } from "../components/StuckHelp";
import Scale from "../components/Scale";
import type { Card, Cluster, Definition, DefinitionDraft, EvalRow, FiveWhys, Question } from "../types";
import { DEFINE_TOOLS } from "../stuck";

const MAX_WHYS = 5;

type Field = "who" | "need" | "insight" | "hmw_text";
const FIELDS: { key: Field; title: string; placeholder: string }[] = [
  { key: "who", title: "누구의 문제인가요?", placeholder: "예: 아침 9시 수업이 있는 통학생" },
  { key: "need", title: "그 사람은 무엇을 원하나요?", placeholder: "앱이나 방법 말고, 바라는 상태" },
  { key: "insight", title: "무엇이 그걸 막고 있나요?", placeholder: "5 Whys에서 가장 깊이 내려간 답" },
  { key: "hmw_text", title: "\"어떻게 하면 ~할 수 있을까?\"로 바꿔 보세요", placeholder: "어떻게 하면 …할 수 있을까?" },
];

type Screen =
  | { s: "whys" }
  | { s: "field"; i: number }
  | { s: "stuck"; from: Screen }
  | { s: "paradox"; from: Screen }
  | { s: "eval"; from: Screen }
  | { s: "saved" };

/** 묶음 하나 파고들기: 5 Whys 한 장씩 → 문제 정의 칸 하나씩. 다른 도구는 "막혔어요" 뒤에. */
export default function ClusterDetail({
  cluster,
  onBack,
  onGoGrow,
}: {
  cluster: Cluster;
  cards: Card[];
  onBack: () => void;
  onGoGrow: () => void;
}) {
  const [screen, setScreen] = useState<Screen>({ s: "whys" });
  const [form, setForm] = useState<DefinitionDraft>({ who: "", need: "", insight: "", hmw_text: "", draft_log_id: null });
  const [version, setVersion] = useState(0);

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
          ...(from.s === "whys"
            ? [
                { key: "paradox", label: "같은 질문만 맴돌아요 → 역설 질문 하나", onPick: () => setScreen({ s: "paradox", from }) },
                { key: "enough", label: "이 정도면 충분해요 → 문제 정의 쓰기", onPick: () => setScreen({ s: "field", i: 0 }) },
              ]
            : DEFINE_TOOLS({ whys: () => setScreen({ s: "whys" }), eval: () => setScreen({ s: "eval", from }), draft })),
        ]}
      />
    );
  }
  if (screen.s === "paradox") return <ParadoxFocus cluster={cluster} kicker={kicker} onDone={() => setScreen(screen.from)} />;
  if (screen.s === "eval") return <EvalFocus cluster={cluster} kicker={kicker} onDone={() => setScreen(screen.from)} />;

  if (screen.s === "whys")
    return (
      <WhysFocus
        cluster={cluster}
        kicker={kicker}
        extraLinks={back}
        onStuck={() => setScreen({ s: "stuck", from: { s: "whys" } })}
        onDone={() => setScreen({ s: "field", i: 0 })}
      />
    );

  if (screen.s === "field") {
    const f = FIELDS[screen.i];
    const last = screen.i === FIELDS.length - 1;
    return (
      <Focus
        kicker={`${kicker} · 문제 정의 ${screen.i + 1}/${FIELDS.length}`}
        title={f.title}
        sub={
          screen.i > 0 ? (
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
          문제 정의 쓰기
        </button>
      </Focus>
    );
  if (!state.question) return <Loading />;
  const q: Question = state.question;
  return (
    <Focus
      kicker={`${kicker} · 왜 ${answered.length + 1}/${MAX_WHYS}`}
      title={q.question_text}
      sub={prev && !q.question_text.includes(prev) ? `방금까지: "${prev}"` : undefined}
      links={
        <>
          <button className="link small" onClick={onStuck}>
            막혔어요
          </button>
          {answered.length > 0 && (
            <button className="link small" onClick={onDone}>
              이 정도면 충분해요 → 문제 정의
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
