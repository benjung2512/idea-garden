import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import QuestionBubble from "../components/QuestionBubble";
import Scale from "../components/Scale";
import OneLine from "../components/OneLine";
import FeedCard from "../components/FeedCard";
import type { Definition, FeedItem, OneLineCard, Question, Score, Solution } from "../types";
import { SCAMPER_KO } from "../types";

type Step = "develop" | "deliver" | "card";

/** 키우기: 문제 정의 → Develop(해결책·SCAMPER) → Deliver(NUF·가정·한 문장 카드) */
/** 발전·전달 단계: 이 주제에서 정의한 문제마다 해결책 → 고르기 → 한 문장 카드 */
export default function Grow({ ideaId }: { ideaId: number }) {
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

function DefinitionWork({ def, onBack }: { def: Definition; onBack: () => void }) {
  const [step, setStep] = useState<Step>("develop");
  const [solutions, setSolutions] = useState<Solution[]>([]);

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
          1. 해결책 쓰기
        </button>
        <button className={step === "deliver" ? "on" : ""} onClick={() => setStep("deliver")}>
          2. 고르기
        </button>
        <button className={step === "card" ? "on" : ""} onClick={() => setStep("card")}>
          3. 한 문장 카드
        </button>
      </div>
      {step === "develop" && <Develop def={def} solutions={solutions} setSolutions={setSolutions} />}
      {step === "deliver" && <Deliver solutions={solutions} />}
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

  async function add(text: string, qid?: number) {
    const s = await api.addSolution(def.id, text, qid);
    setSolutions((ss) => [...ss, s]);
    if (qid) setCards((cs) => cs.map((c) => (c.id === qid ? { ...c, answer_text: text } : c)));
  }

  async function scamper() {
    setLoading(true);
    setError("");
    try {
      const n = await api.scamperCards(def.id, 4);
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
      <p className="muted small">먼저 떠오르는 해결책을 직접 적어 보세요. 막히면 SCAMPER 카드를 받아요.</p>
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

      <Similar def={def} />

      <h3>SCAMPER 카드</h3>
      <div className="scamper-grid">
        {open.map((c) => (
          <ScamperCard key={c.id} q={c} onUse={(t) => add(t, c.id)} onChange={(nq) => setCards((cs) => cs.map((x) => (x.id === nq.id ? nq : x)))} />
        ))}
      </div>
      {error && <p className="error">{error}</p>}
      <button className="ghost" disabled={loading} onClick={scamper}>
        {loading ? "카드를 고르는 중…" : open.length ? "카드 더 받기" : "SCAMPER 카드 받기"}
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
      <p className="muted small">카드에 담을 해결책을 고르고, 처음 보는 사람도 바로 이해할 한 문장으로 다듬어요.</p>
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
      <div className="row">
        <button className="ghost" disabled={!picked.length || loading} onClick={draft}>
          {loading ? "다듬는 중…" : "신선의 초안 받기"}
        </button>
      </div>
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
