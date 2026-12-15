import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import QuestionBubble from "../components/QuestionBubble";
import Scale from "../components/Scale";
import OneLine from "../components/OneLine";
import FeedCard from "../components/FeedCard";
import StuckHelp from "../components/StuckHelp";
import type { Definition, FailStage, FeedItem, OneLineCard, Question, Score, Solution, SolutionTest } from "../types";
import { SCAMPER_KO } from "../types";
import { DELIVER_TOOLS, DEVELOP_TOOLS } from "../stuck";

type Step = "develop" | "deliver" | "test" | "card";

export interface GrowNav {
  /** 테스트가 실패했을 때 발견·정의 단계로 돌아가기 */
  onGoStage: (s: "discover" | "define") => void;
  /** 지금 발전(develop)인지 전달(deliver)인지 위로 알려 준다 (떠오른 아이디어 출처) */
  onStep: (s: "develop" | "deliver") => void;
}

/** 키우기: 문제 정의 → Develop(해결책·SCAMPER) → Deliver(NUF·가정·한 문장 카드) */
/** 발전·전달 단계: 이 주제에서 정의한 문제마다 해결책 → 고르기 → 한 문장 카드 */
export default function Grow({ ideaId, nav }: { ideaId: number; nav: GrowNav }) {
  const [defs, setDefs] = useState<Definition[]>([]);
  const [open, setOpen] = useState<Definition | null>(null);

  function reload() {
    api.definitions(ideaId).then(setDefs);
  }
  useEffect(reload, [ideaId]);

  if (open) {
    return (
      <DefinitionWork
        def={open}
        nav={nav}
        onBack={() => {
          setOpen(null);
          reload();
        }}
      />
    );
  }

  return (
    <section>
      <h3>정의한 문제</h3>
      {defs.length === 0 && (
        <p className="empty">정의 단계에서 묶음을 들여다보고 문제 정의를 저장하면 여기에 나타나요.</p>
      )}
      {defs.map((d) => (
        <button key={d.id} className="def-item" onClick={() => setOpen(d)}>
          <span className="small muted">
            {d.who}는 {d.need}이 필요하다
          </span>
          <strong>{d.hmw_text}</strong>
        </button>
      ))}
    </section>
  );
}

/** 키우기 탭 아래: 지금까지 심은 한 문장 카드 + 예시 사례 둘러보기 */
export function GardenExtras() {
  const [gallery, setGallery] = useState<OneLineCard[]>([]);
  useEffect(() => {
    api.gallery().then(setGallery);
  }, []);
  return (
    <>
      {gallery.length > 0 && (
        <>
          <h3>내 정원</h3>
          <div className="gallery">
            {gallery.map((c) => (
              <OneLine key={c.id} sentence={c.sentence} style={c.style} />
            ))}
          </div>
        </>
      )}
      <Browse />
    </>
  );
}

function DefinitionWork({ def, nav, onBack }: { def: Definition; nav: GrowNav; onBack: () => void }) {
  const [step, setStepRaw] = useState<Step>("develop");
  const [solutions, setSolutions] = useState<Solution[]>([]);
  const setStep = (s: Step) => {
    setStepRaw(s);
    nav.onStep(s === "develop" ? "develop" : "deliver");
  };

  useEffect(() => {
    api.solutions(def.id).then(setSolutions);
  }, [def.id]);

  return (
    <section>
      <button className="link" onClick={onBack}>
        ← 정의한 문제 목록
      </button>
      <div className="whys-head">
        <p className="small muted">
          {def.who}는 {def.need}이 필요하다. 왜냐하면 {def.insight}
        </p>
        <h2>{def.hmw_text}</h2>
      </div>
      <div className="seg">
        <button className={step === "develop" ? "on" : ""} onClick={() => setStep("develop")}>
          1. 해결책
        </button>
        <button className={step === "deliver" ? "on" : ""} onClick={() => setStep("deliver")}>
          2. 고르기
        </button>
        <button className={step === "test" ? "on" : ""} onClick={() => setStep("test")}>
          3. 테스트
        </button>
        <button className={step === "card" ? "on" : ""} onClick={() => setStep("card")}>
          4. 카드
        </button>
      </div>
      {step === "develop" && <Develop def={def} solutions={solutions} setSolutions={setSolutions} />}
      {step === "deliver" && <Deliver solutions={solutions} />}
      {step === "test" && (
        <TestStep
          def={def}
          solutions={solutions}
          onNewSolution={(sol) => setSolutions((ss) => [...ss, sol])}
          onGoBack={(st) => (st === "develop" ? setStep("develop") : nav.onGoStage(st))}
        />
      )}
      {step === "card" && <CardStep def={def} solutions={solutions} />}
    </section>
  );
}

// ---------------- Develop ----------------

function Develop({
  def,
  solutions,
  setSolutions,
}: {
  def: Definition;
  solutions: Solution[];
  setSolutions: React.Dispatch<React.SetStateAction<Solution[]>>;
}) {
  const [draft, setDraft] = useState("");
  const [cards, setCards] = useState<Question[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [grouped, setGrouped] = useState(false);

  useEffect(() => {
    api.scamperList(def.id).then(setCards);
  }, [def.id]);

  async function add(text: string, qid?: number, type?: string) {
    const s = await api.addSolution(def.id, text, qid, type);
    setSolutions((ss) => [...ss, s]);
    if (qid) setCards((cs) => cs.map((c) => (c.id === qid ? { ...c, answer_text: text } : c)));
  }

  async function scamper() {
    setLoading(true);
    setError("");
    try {
      const n = await api.scamperCards(def.id, 1); // 한 장씩 뽑아야 생각이 이어진다
      setCards((cs) => [...cs, ...n]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "카드를 받지 못했어요");
    } finally {
      setLoading(false);
    }
  }

  async function group() {
    const gs = await api.groupSolutions(def.id);
    setSolutions(gs.flatMap((g) => g.solutions).sort((a, b) => a.id - b.id));
    setGrouped(true);
  }

  const open = cards.filter((c) => !c.answer_text && c.feedback !== "skip");
  const groupSize = (gid: number | null) => solutions.filter((s) => s.group_id === gid).length;

  return (
    <div>
      <p className="muted small">먼저 떠오르는 해결책을 직접 적어 보세요. 엉뚱해도, 앱이 아니어도 괜찮아요.</p>
      <div className="composer">
        <textarea
          rows={2}
          value={draft}
          placeholder="해결책 한 가지"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && draft.trim()) {
              e.preventDefault();
              add(draft.trim());
              setDraft("");
            }
          }}
        />
        <button
          className="primary"
          disabled={!draft.trim()}
          onClick={() => {
            add(draft.trim());
            setDraft("");
          }}
        >
          추가
        </button>
      </div>

      <ul className="sol-list">
        {solutions.map((s) => (
          <li key={s.id} className={grouped && groupSize(s.group_id) > 1 ? "dup" : ""}>
            <span>{s.text}</span>
            <span className="badges">
              {s.scamper_type && <span className="badge">{SCAMPER_KO[s.scamper_type] ?? s.scamper_type}</span>}
              {grouped && groupSize(s.group_id) > 1 && <span className="badge warn">비슷함 #{s.group_id}</span>}
              <button
                className="x"
                aria-label="삭제"
                onClick={async () => {
                  await api.deleteSolution(s.id);
                  setSolutions((ss) => ss.filter((x) => x.id !== s.id));
                }}
              >
                ×
              </button>
            </span>
          </li>
        ))}
      </ul>
      {solutions.length >= 2 && (
        <button className="ghost" onClick={group}>
          비슷한 해결책 정리
        </button>
      )}

      <StuckHelp tools={DEVELOP_TOOLS(scamper)} />

      <ConcreteCards onUse={(t, type) => add(t, undefined, type)} />

      <Similar def={def} />

      <h3>SCAMPER 카드</h3>
      <div className="scamper-grid">
        {open.map((c) => (
          <ScamperCard key={c.id} q={c} onUse={(t) => add(t, c.id)} onChange={(nq) => setCards((cs) => cs.map((x) => (x.id === nq.id ? nq : x)))} />
        ))}
      </div>
      {error && <p className="error">{error}</p>}
      <button className="ghost" disabled={loading} onClick={scamper}>
        {loading ? "카드를 고르는 중…" : "SCAMPER 카드 한 장 뽑기"}
      </button>
    </div>
  );
}

function ScamperCard({ q, onUse, onChange }: { q: Question; onUse: (t: string) => void; onChange: (q: Question) => void }) {
  const [text, setText] = useState("");
  const type = String(q.raw_output?.type ?? "");
  return (
    <div className="scamper">
      <span className="scamper-type">{SCAMPER_KO[type] ?? type}</span>
      <p>{q.question_text}</p>
      <textarea rows={2} placeholder="이 카드로 떠오른 해결책" value={text} onChange={(e) => setText(e.target.value)} />
      <div className="row">
        <button className="primary" disabled={!text.trim()} onClick={() => onUse(text.trim())}>
          해결책으로 심기
        </button>
        <button className="link small" onClick={async () => onChange(await api.feedback(q.id, "skip"))}>
          넘기기
        </button>
        <button
          className={`link small ${q.feedback === "like" ? "on" : ""}`}
          aria-pressed={q.feedback === "like"}
          onClick={async () => onChange(await api.feedback(q.id, "like"))}
        >
          {q.feedback === "like" ? "좋은 카드 ✓" : "좋은 카드"}
        </button>
      </div>
    </div>
  );
}

/** 구체화 카드 세 장 (고정 질문, AI 없음): 막연한 말을 실제 이름으로, 어려운 가정을 없애 줄 파트너, 전달 경로 */
const CONCRETE: { type: string; title: string; q: string }[] = [
  {
    type: "concrete_name",
    title: "실제 이름으로",
    q: "해결책 속 막연한 말(장소, 가게, 사람, 물건)을 실제 이름으로 바꾸면 어떻게 되나요? 예: 근처 가게 → 학교 앞 편의점",
  },
  {
    type: "concrete_partner",
    title: "손잡을 곳",
    q: "이 해결책에서 가장 어려운 부분을 이미 해결하고 있는 회사나 사람은 누구인가요? 그곳과 손잡으면 어떻게 달라지나요?",
  },
  {
    type: "concrete_channel",
    title: "전달 경로",
    q: "이 해결책은 사용자 손에 어떻게 전달되나요? 어디서 처음 만나고, 무엇을 받게 되나요?",
  },
];

function ConcreteCards({ onUse }: { onUse: (text: string, type: string) => Promise<void> }) {
  return (
    <details className="concrete">
      <summary>
        <h3>구체화 카드 3장</h3>
        <span className="muted small">실제 이름으로 · 손잡을 곳 · 전달 경로</span>
      </summary>
      <p className="muted small">떠올린 해결책 하나를 골라 이 질문들로 다듬어 보세요. 다듬은 해결책은 새 해결책으로 심어요.</p>
      <div className="scamper-grid">
        {CONCRETE.map((c) => (
          <ConcreteCard key={c.type} c={c} onUse={onUse} />
        ))}
      </div>
    </details>
  );
}

function ConcreteCard({ c, onUse }: { c: (typeof CONCRETE)[number]; onUse: (text: string, type: string) => Promise<void> }) {
  const [text, setText] = useState("");
  return (
    <div className="scamper">
      <span className="scamper-type">{c.title}</span>
      <p>{c.q}</p>
      <textarea rows={2} placeholder="다듬은 해결책" value={text} onChange={(e) => setText(e.target.value)} />
      <button
        className="primary"
        disabled={!text.trim()}
        onClick={async () => {
          await onUse(text.trim(), c.type);
          setText("");
        }}
      >
        해결책으로 심기
      </button>
    </div>
  );
}

// ---------------- Deliver: NUF + 가정 ----------------

function Deliver({ solutions }: { solutions: Solution[] }) {
  const [scores, setScores] = useState<Record<number, Score>>({});
  const did = solutions[0]?.definition_id;

  useEffect(() => {
    if (!did) return;
    api.scores(did).then((ss) => setScores(Object.fromEntries(ss.map((s) => [s.solution_id, s]))));
  }, [did]);

  if (solutions.length === 0) return <p className="empty">먼저 해결책을 적어 주세요.</p>;

  const sorted = [...solutions].sort((a, b) => (scores[b.id]?.total ?? -1) - (scores[a.id]?.total ?? -1));
  const update = (s: Score) => setScores((m) => ({ ...m, [s.solution_id]: s }));

  return (
    <div>
      <p className="muted small">
        해결책마다 새로움(N)·유용함(U)·실현 가능성(F)을 1~5점으로 매겨요. 점수가 높은 것부터 위로 올라와요.
      </p>
      {sorted.map((s) => (
        <NufRow key={s.id} solution={s} score={scores[s.id]} onScore={update} />
      ))}
    </div>
  );
}

function NufRow({ solution, score, onScore }: { solution: Solution; score?: Score; onScore: (s: Score) => void }) {
  const [open, setOpen] = useState(false);
  const [newItem, setNewItem] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const items = score?.assumptions ?? [];

  async function set(k: "new" | "useful" | "feasible", v: number) {
    onScore(await api.setScore(solution.id, { [k]: v }));
  }
  async function saveItems(next: typeof items) {
    // 체크는 바로 보이게 먼저 반영하고, 서버 응답으로 맞춘다
    if (score) onScore({ ...score, assumptions: next });
    onScore(await api.setScore(solution.id, { assumptions: next }));
  }
  async function ai() {
    setLoading(true);
    setError("");
    try {
      onScore(await api.aiAssumptions(solution.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "가정을 받지 못했어요");
    } finally {
      setLoading(false);
    }
  }

  const checked = items.filter((a) => a.checked).length;

  return (
    <div className="nuf card">
      <div className="nuf-head">
        <p>{solution.text}</p>
        <strong className="total">{score?.total ?? "–"}</strong>
      </div>
      {(["new", "useful", "feasible"] as const).map((k) => (
        <div key={k} className="nuf-line">
          <span className="small">{{ new: "N 새로움", useful: "U 유용함", feasible: "F 실현 가능성" }[k]}</span>
          <Scale value={score?.[k] ?? null} onChange={(v) => set(k, v)} />
        </div>
      ))}
      <button className="link small" onClick={() => setOpen(!open)}>
        {open ? "가정 접기" : `가정 체크리스트 ${items.length ? `(${checked}/${items.length} 확인)` : ""}`}
      </button>
      {open && (
        <div className="assumptions">
          <p className="muted small">이 해결책이 통하려면 참이어야 하는 것들이에요. 확인한 것에 체크해요.</p>
          {items.map((a, i) => (
            <label key={i} className="check">
              <input
                type="checkbox"
                checked={a.checked}
                onChange={() => saveItems(items.map((x, j) => (j === i ? { ...x, checked: !x.checked } : x)))}
              />
              <span>
                {a.text} {a.source === "ai" && <span className="muted small">🧙</span>}
              </span>
            </label>
          ))}
          <div className="row">
            <input placeholder="가정 직접 추가" value={newItem} onChange={(e) => setNewItem(e.target.value)} />
            <button
              className="ghost"
              disabled={!newItem.trim()}
              onClick={() => {
                saveItems([...items, { text: newItem.trim(), checked: false, source: "user" }]);
                setNewItem("");
              }}
            >
              추가
            </button>
          </div>
          {error && <p className="error">{error}</p>}
          <button className="ghost" disabled={loading} onClick={ai}>
            {loading ? "가정을 찾는 중…" : "신선에게 가정 받기"}
          </button>
        </div>
      )}
    </div>
  );
}

// ---------------- Deliver: 가장 작은 테스트 ----------------

const FAIL_OPTIONS: { key: FailStage; label: string; hint: string }[] = [
  { key: "develop", label: "발전으로", hint: "다른 해결책을 테스트해요" },
  { key: "define", label: "정의로", hint: "문제 정의나 HMW를 다시 봐요" },
  { key: "discover", label: "발견으로", hint: "사람과 상황을 더 알아봐요" },
];
const FAIL_KO = Object.fromEntries(FAIL_OPTIONS.map((o) => [o.key, o.label])) as Record<FailStage, string>;
const DAYS = [
  { n: 0, label: "오늘" },
  { n: 3, label: "3일 뒤" },
  { n: 7, label: "1주 뒤" },
  { n: 14, label: "2주 뒤" },
];
const DECISION_KO = { keep: "유지", modify: "수정", drop: "버리기" } as const;

/**
 * Deliver는 완성이 아니라 작게 시험해 보는 단계.
 * 가설 · 할 일(시제품) · 성공 기준 · 실패하면 갈 곳 → 며칠 뒤 결과 · 배운 것 · 유지/수정/버리기. 모두 사용자가 쓴다.
 */
function TestStep({
  def,
  solutions,
  onNewSolution,
  onGoBack,
}: {
  def: Definition;
  solutions: Solution[];
  onNewSolution: (s: Solution) => void;
  onGoBack: (s: FailStage) => void;
}) {
  const [scores, setScores] = useState<Record<number, Score>>({});
  const [sid, setSid] = useState<number | null>(null);
  const [tests, setTests] = useState<SolutionTest[]>([]);
  const [hypothesis, setHypothesis] = useState("");
  const [action, setAction] = useState("");
  const [criterion, setCriterion] = useState("");
  const [onFail, setOnFail] = useState<FailStage | null>(null);
  const [days, setDays] = useState(7);
  const [justSaved, setJustSaved] = useState<SolutionTest | null>(null);
  const [formOpen, setFormOpen] = useState(false);

  useEffect(() => {
    api.scores(def.id).then((ss) => {
      setScores(Object.fromEntries(ss.map((x) => [x.solution_id, x])));
      const best = ss.filter((x) => x.total !== null).sort((a, b) => b.total! - a.total!)[0];
      setSid((cur) => cur ?? best?.solution_id ?? solutions[0]?.id ?? null);
    });
  }, [def.id, solutions]);

  useEffect(() => {
    setJustSaved(null);
    if (sid) api.tests(sid).then(setTests);
  }, [sid]);

  if (solutions.length === 0) return <p className="empty">먼저 해결책을 적어 주세요.</p>;

  const assumptions = sid ? scores[sid]?.assumptions ?? [] : [];
  const ready = sid && hypothesis.trim() && action.trim() && criterion.trim() && onFail;

  async function save() {
    if (!ready) return;
    const t = await api.addTest(sid!, {
      hypothesis: hypothesis.trim(),
      action: action.trim(),
      success_criterion: criterion.trim(),
      on_fail: onFail!,
      check_after_days: days,
    });
    setTests((ts) => [...ts, t]);
    setJustSaved(t);
    setFormOpen(false);
    setHypothesis("");
    setAction("");
    setCriterion("");
    setOnFail(null);
  }

  return (
    <div className="tests">
      <p className="muted small">
        전달 단계는 완성해서 내놓는 게 아니라 작게 시험해 보는 단계예요. 이번 주에, 돈을 거의 안 쓰고 해 볼 수 있는 테스트 하나를 정해요.
      </p>

      <label className="field">
        <span>테스트할 해결책</span>
        <select value={sid ?? ""} onChange={(e) => setSid(Number(e.target.value))}>
          {solutions.map((x) => (
            <option key={x.id} value={x.id}>
              {x.text}
            </option>
          ))}
        </select>
      </label>

      {tests.map((t) => (
        <TestCard key={t.id} t={t} onChange={(nt) => setTests((ts) => ts.map((x) => (x.id === nt.id ? nt : x)))} onGoBack={onGoBack} />
      ))}

      {justSaved && <PartnerPrompt def={def} hypothesis={justSaved.hypothesis} onNewSolution={onNewSolution} />}

      {tests.length > 0 && !formOpen ? (
        <button className="ghost" onClick={() => setFormOpen(true)}>
          + 이 해결책으로 테스트 하나 더
        </button>
      ) : (
        <>
          <h3>{tests.length ? "새 테스트" : "가장 작은 테스트"}</h3>
          <label className="field">
            <span>1. 확인할 가설: 이 해결책이 통하려면 무엇이 사실이어야 하나요?</span>
            <textarea rows={2} value={hypothesis} onChange={(e) => setHypothesis(e.target.value)} />
          </label>
          {assumptions.length > 0 && (
            <div className="pick">
              <span className="small muted">가정 체크리스트에서 고르기:</span>
              {assumptions.map((a, i) => (
                <button key={i} className={`pill${hypothesis === a.text ? " on" : ""}`} onClick={() => setHypothesis(a.text)}>
                  {a.text}
                </button>
              ))}
            </div>
          )}
          <label className="field">
            <span>2. 할 일: 누구에게, 어디서, 무엇을 들고 해 보나요? (앱 없이 사람이 흉내 내도 돼요)</span>
            <textarea rows={2} value={action} onChange={(e) => setAction(e.target.value)} />
          </label>
          <label className="field">
            <span>3. 성공 기준: 해 보기 전에 숫자로 (무엇 중 몇 개인지까지)</span>
            <textarea rows={2} value={criterion} onChange={(e) => setCriterion(e.target.value)} />
          </label>
          <div className="field">
            <span>4. 기준에 못 미치면 어디로 돌아갈까요?</span>
            <div className="choice-col">
              {FAIL_OPTIONS.map((o) => (
                <button key={o.key} className={`pill${onFail === o.key ? " on" : ""}`} onClick={() => setOnFail(o.key)}>
                  {o.label} <span className="muted small">· {o.hint}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="field">
            <span>결과는 언제 물어볼까요?</span>
            <div className="pick">
              {DAYS.map((d) => (
                <button key={d.n} className={`pill${days === d.n ? " on" : ""}`} onClick={() => setDays(d.n)}>
                  {d.label}
                </button>
              ))}
            </div>
          </div>
          <StuckHelp tools={DELIVER_TOOLS} />
          <button className="primary wide" disabled={!ready} onClick={save}>
            테스트 계획 저장
          </button>
        </>
      )}
    </div>
  );
}

/** 테스트를 정한 뒤: 가장 어려운 가정을 없애 줄 곳을 떠올리면 발전 단계의 새 해결책이 된다. */
function PartnerPrompt({
  def,
  hypothesis,
  onNewSolution,
}: {
  def: Definition;
  hypothesis: string;
  onNewSolution: (s: Solution) => void;
}) {
  const [text, setText] = useState("");
  const [added, setAdded] = useState(false);
  if (added) return <p className="small muted">🌿 새 해결책으로 심었어요. 발전 단계에서 볼 수 있어요.</p>;
  return (
    <div className="partner card">
      <p className="small">
        가설 "{hypothesis}"을(를) 확인하기 어렵다면, <b>누구와 손잡으면 쉬워질까요?</b>
      </p>
      <textarea rows={2} placeholder="떠오른 해결책 (안 떠오르면 그냥 넘어가도 돼요)" value={text} onChange={(e) => setText(e.target.value)} />
      <button
        className="ghost"
        disabled={!text.trim()}
        onClick={async () => {
          onNewSolution(await api.addSolution(def.id, text.trim(), undefined, "concrete_partner"));
          setAdded(true);
        }}
      >
        새 해결책으로 심기
      </button>
    </div>
  );
}

function TestCard({
  t,
  onChange,
  onGoBack,
}: {
  t: SolutionTest;
  onChange: (t: SolutionTest) => void;
  onGoBack: (s: FailStage) => void;
}) {
  const [result, setResult] = useState(t.result ?? "");
  const [learned, setLearned] = useState(t.learned ?? "");
  const [error, setError] = useState("");
  const due = new Date(t.due_at);
  const isDue = due.getTime() <= Date.now();

  async function decide(decision: "keep" | "modify" | "drop") {
    setError("");
    try {
      onChange(await api.editTest(t.id, { result: result.trim(), learned: learned.trim(), decision }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했어요");
    }
  }

  return (
    <div className={`test card${t.decision ? " decided" : ""}`}>
      <dl className="test-lines">
        <dt>가설</dt>
        <dd>{t.hypothesis}</dd>
        <dt>할 일</dt>
        <dd>{t.action}</dd>
        <dt>성공 기준</dt>
        <dd>{t.success_criterion}</dd>
        <dt>못 미치면</dt>
        <dd>{FAIL_KO[t.on_fail as FailStage]}</dd>
      </dl>
      {t.decision ? (
        <>
          <p className="small">
            결과: {t.result}
            {t.learned && <> · 배운 것: {t.learned}</>}
          </p>
          <p>
            <span className="badge">{DECISION_KO[t.decision]}</span>
          </p>
          {t.decision !== "keep" && (
            <button className="ghost" onClick={() => onGoBack(t.on_fail as FailStage)}>
              {FAIL_KO[t.on_fail as FailStage]} 돌아가기
            </button>
          )}
        </>
      ) : (
        <>
          <p className="small muted">
            {isDue ? "테스트 해 보셨어요? 결과를 적어 주세요." : `${due.toLocaleDateString("ko-KR")}에 결과를 물어볼게요. 미리 적어도 돼요.`}
          </p>
          <textarea rows={2} placeholder="결과 (숫자 그대로)" value={result} onChange={(e) => setResult(e.target.value)} />
          <textarea rows={2} placeholder="배운 것" value={learned} onChange={(e) => setLearned(e.target.value)} />
          {error && <p className="error">{error}</p>}
          <div className="row">
            {(Object.keys(DECISION_KO) as (keyof typeof DECISION_KO)[]).map((k) => (
              <button key={k} className={k === "keep" ? "primary" : "ghost"} disabled={!result.trim()} onClick={() => decide(k)}>
                {DECISION_KO[k]}
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

// ---------------- 한 문장 카드 ----------------

const THEMES = ["forest", "clay", "harbour", "ink"];

function CardStep({ def, solutions }: { def: Definition; solutions: Solution[] }) {
  const [picked, setPicked] = useState<number[]>([]);
  const [sentence, setSentence] = useState("");
  const [draftId, setDraftId] = useState<number | null>(null);
  const [theme, setTheme] = useState("forest");
  const [emoji, setEmoji] = useState("🌱");
  const [versions, setVersions] = useState<OneLineCard[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.cardVersions(def.id).then((vs) => {
      setVersions(vs);
      if (vs[0]) {
        setSentence(vs[0].sentence);
        setPicked(vs[0].solution_ids);
        setTheme(vs[0].style?.theme ?? "forest");
        setEmoji(vs[0].style?.emoji ?? "🌱");
      }
    });
    if (solutions.length)
      api.scores(def.id).then((ss) => {
        const best = ss.filter((s) => s.total !== null).sort((a, b) => b.total! - a.total!)[0];
        setPicked((p) => (p.length ? p : best ? [best.solution_id] : []));
      });
  }, [def.id, solutions.length]);

  async function draft() {
    setLoading(true);
    setError("");
    try {
      const d = await api.cardDraft(def.id, picked);
      setSentence(d.sentence);
      setDraftId(d.draft_log_id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "초안을 받지 못했어요");
    } finally {
      setLoading(false);
    }
  }

  async function save() {
    const c = await api.saveCard(def.id, {
      sentence: sentence.trim(),
      solution_ids: picked,
      style: { theme, emoji },
      draft_log_id: draftId,
    });
    setVersions((vs) => [c, ...vs]);
  }

  if (solutions.length === 0) return <p className="empty">먼저 해결책을 적어 주세요.</p>;

  return (
    <div>
      <p className="muted small">
        카드에 담을 해결책을 고르고, 처음 보는 사람도 바로 이해할 한 문장으로 다듬어요. 테스트 결과를 보고 유지·수정을 정한 뒤에 다듬으면 더 좋아요.
      </p>
      <div className="pick col">
        {solutions.map((s) => (
          <label key={s.id} className="check">
            <input
              type="checkbox"
              checked={picked.includes(s.id)}
              onChange={() => setPicked((p) => (p.includes(s.id) ? p.filter((x) => x !== s.id) : [...p, s.id]))}
            />
            <span>{s.text}</span>
          </label>
        ))}
      </div>
      <textarea rows={2} placeholder="한 문장" value={sentence} onChange={(e) => setSentence(e.target.value)} />
      {picked.length > 0 && (
        <StuckHelp tools={[{ key: "draft", label: "문장이 안 써져요 → 신선의 초안 보기", onPick: draft }]} />
      )}
      {loading && <p className="muted small">다듬는 중…</p>}
      <div className="row style-pick">
        {THEMES.map((t) => (
          <button key={t} className={`swatch t-${t} ${theme === t ? "on" : ""}`} onClick={() => setTheme(t)} aria-label={t} />
        ))}
        <input className="emoji" value={emoji} maxLength={4} onChange={(e) => setEmoji(e.target.value)} />
      </div>
      {error && <p className="error">{error}</p>}
      <OneLine sentence={sentence || "여기에 한 문장이 들어가요"} style={{ theme, emoji }} />
      <button className="primary wide" disabled={!sentence.trim() || !picked.length} onClick={save}>
        카드 심기 (v{(versions[0]?.version ?? 0) + 1})
      </button>
      {versions.length > 0 && (
        <details className="versions">
          <summary className="muted small">저장한 버전 {versions.length}개</summary>
          {versions.map((v) => (
            <p key={v.id} className="small">
              v{v.version} · {v.sentence}
            </p>
          ))}
        </details>
      )}
    </div>
  );
}

// ---------------- 정보 피드 (목업) ----------------

/** Develop에서 막혔을 때: 내 문제와 본질이 비슷한 사례 3개 */
function Similar({ def }: { def: Definition }) {
  const [found, setFound] = useState<{ item: FeedItem; similarity: number }[] | null>(null);
  const [loading, setLoading] = useState(false);
  async function load() {
    setLoading(true);
    try {
      setFound(await api.feedFor(def.id));
    } finally {
      setLoading(false);
    }
  }
  return (
    <div className="feed">
      <h3>비슷한 문제를 푼 사례</h3>
      {!found && (
        <>
          <p className="intro">막혔다면, 내 문제와 본질이 비슷한 다른 분야의 사례를 보고 힌트를 얻어 보세요.</p>
          <button className="ghost" disabled={loading} onClick={load}>
            {loading ? "사례를 찾는 중…" : "비슷한 사례 보기"}
          </button>
        </>
      )}
      {found?.length === 0 && <p className="muted small">아직 비슷한 사례가 없어요.</p>}
      {found?.map((f) => (
        <FeedCard key={f.item.id} item={f.item} context={{ type: "definition", id: def.id }} />
      ))}
    </div>
  );
}

const FEED_TAGS = ["생활", "교육", "이동", "식품", "금융", "의료", "주거", "물류", "업무", "환경"];

/** 사례 둘러보기 (분야별) */
function Browse() {
  const [tag, setTag] = useState<string | undefined>(undefined);
  const [items, setItems] = useState<FeedItem[]>([]);
  const [shown, setShown] = useState(5);
  useEffect(() => {
    api.feed(tag).then(setItems);
    setShown(5);
  }, [tag]);
  return (
    <div className="feed">
      <h3>사례 둘러보기</h3>
      <div className="pick">
        <button className={`pill ${!tag ? "on" : ""}`} onClick={() => setTag(undefined)}>
          전체
        </button>
        {FEED_TAGS.map((t) => (
          <button key={t} className={`pill ${tag === t ? "on" : ""}`} onClick={() => setTag(t)}>
            {t}
          </button>
        ))}
      </div>
      {items.slice(0, shown).map((i) => (
        <FeedCard key={i.id} item={i} context={{ type: "browse" }} />
      ))}
      {items.length > shown && (
        <button className="ghost" onClick={() => setShown(shown + 5)}>
          사례 더 보기
        </button>
      )}
    </div>
  );
}
