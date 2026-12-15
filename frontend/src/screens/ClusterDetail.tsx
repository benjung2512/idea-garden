import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import AskList from "../components/AskList";
import FiveWhysPanel from "../components/FiveWhysPanel";
import Scale from "../components/Scale";
import StuckHelp from "../components/StuckHelp";
import { DEFINE_TOOLS } from "../stuck";
import type { Card, Cluster, Definition, DefinitionDraft, EvalRow, Question } from "../types";

type Section = "whys" | "paradox" | "eval" | "define";

const SECTIONS: { key: Section; label: string }[] = [
  { key: "whys", label: "5Whys" },
  { key: "paradox", label: "역설" },
  { key: "eval", label: "평가" },
  { key: "define", label: "문제 정의" },
];

/** 묶음 하나를 깊이 들여다보는 화면: 5Whys → 역설 질문 → 평가 → 문제 정의·HMW */
export default function ClusterDetail({
  cluster,
  cards,
  onBack,
  onGoGrow,
}: {
  cluster: Cluster;
  cards: Card[];
  onBack: () => void;
  onGoGrow: () => void;
}) {
  const [section, setSection] = useState<Section>("whys");

  return (
    <section>
      <button className="link" onClick={onBack}>
        ← 묶음으로
      </button>
      <div className="seg">
        {SECTIONS.map((s, i) => (
          <button key={s.key} className={section === s.key ? "on" : ""} onClick={() => setSection(s.key)}>
            {i + 1}. {s.label}
          </button>
        ))}
      </div>
      {section === "whys" && <FiveWhysPanel cluster={cluster} cards={cards} />}
      {section === "paradox" && <Paradox cluster={cluster} />}
      {section === "eval" && <Evaluation cluster={cluster} />}
      {section === "define" && <DefineForm cluster={cluster} onGoGrow={onGoGrow} onSection={setSection} />}
    </section>
  );
}

function Paradox({ cluster }: { cluster: Cluster }) {
  const [qs, setQs] = useState<Question[]>([]);
  useEffect(() => {
    api.paradoxList(cluster.id).then(setQs);
  }, [cluster.id]);
  return (
    <div>
      <p className="muted small">이 묶음 안에서 서로 부딪히는 마음이나 모순을 들여다보는 질문이에요.</p>
      <AskList
        questions={qs}
        setQuestions={setQs}
        onAsk={() => api.paradoxAsk(cluster.id)}
        askLabel={qs.length ? "역설 질문 하나 더" : "역설 질문 받기"}
      />
    </div>
  );
}

function Evaluation({ cluster }: { cluster: Cluster }) {
  const [rows, setRows] = useState<EvalRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.evaluation(cluster.id).then(setRows);
  }, [cluster.id]);

  const allUser = rows.length > 0 && rows.every((r) => r.user_score);
  const hasAi = rows.some((r) => r.ai_score);

  async function set(criterion: string, v: number) {
    setRows(await api.setEvaluation(cluster.id, { [criterion]: v }));
  }

  async function ai() {
    setLoading(true);
    setError("");
    try {
      setRows(await api.aiEvaluation(cluster.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "AI 의견을 받지 못했어요");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="eval">
      <p className="muted small">먼저 직접 1~5점을 매겨 보세요. 다 매기면 신선의 의견을 볼 수 있어요.</p>
      {rows.map((r) => {
        const gap = r.user_score && r.ai_score ? Math.abs(r.user_score - r.ai_score) : 0;
        return (
          <div key={r.criterion} className="eval-row">
            <div className="eval-head">
              <strong>{r.label}</strong>
              <Scale value={r.user_score} onChange={(v) => set(r.criterion, v)} />
            </div>
            {r.ai_score && (
              <p className={`ai-note ${gap >= 2 ? "gap" : ""}`}>
                🧙 {r.ai_score}점 · {r.ai_reason}
                {gap >= 2 && <span className="small"> (내 점수와 {gap}점 차이, 왜 다를까요?)</span>}
              </p>
            )}
          </div>
        );
      })}
      {error && <p className="error">{error}</p>}
      <button className="primary" disabled={!allUser || loading} onClick={ai}>
        {loading ? "신선이 살펴보는 중…" : hasAi ? "신선의 의견 다시 받기" : "신선의 의견 보기"}
      </button>
    </div>
  );
}

const EMPTY: DefinitionDraft = { who: "", need: "", insight: "", hmw_text: "", draft_log_id: null };

function DefineForm({
  cluster,
  onGoGrow,
  onSection,
}: {
  cluster: Cluster;
  onGoGrow: () => void;
  onSection: (s: Section) => void;
}) {
  const [form, setForm] = useState<DefinitionDraft>(EMPTY);
  const [versions, setVersions] = useState<Definition[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api.definition(cluster.id).then((s) => {
      setVersions(s.versions);
      if (s.latest) {
        const { who, need, insight, hmw_text } = s.latest;
        setForm({ who, need, insight, hmw_text, draft_log_id: null });
      }
    });
  }, [cluster.id]);

  async function draft() {
    setLoading(true);
    setError("");
    try {
      setForm(await api.definitionDraft(cluster.id));
      setSaved(false);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "초안을 받지 못했어요");
    } finally {
      setLoading(false);
    }
  }

  async function save() {
    const d = await api.saveDefinition(cluster.id, form);
    setVersions((vs) => [d, ...vs]);
    setSaved(true);
  }

  const field = (k: keyof DefinitionDraft, label: string, ph: string) => (
    <label className="field">
      <span>{label}</span>
      <textarea
        rows={2}
        placeholder={ph}
        value={(form[k] as string) ?? ""}
        onChange={(e) => {
          setForm({ ...form, [k]: e.target.value });
          setSaved(false);
        }}
      />
    </label>
  );
  const ready = form.who.trim() && form.need.trim() && form.insight.trim() && form.hmw_text.trim();

  return (
    <div className="define">
      <p className="muted small">지금까지의 답을 내 말로 한 문장에 모아요. 막히면 아래 도구를 골라 써 보세요.</p>
      <div className="def-preview">
        <b>{form.who || "[누구]"}</b>는 <b>{form.need || "[무엇]"}</b>이 필요하다. 왜냐하면{" "}
        <b>{form.insight || "[인사이트]"}</b>
      </div>
      {field("who", "누구", "예: 아침 9시 수업이 있는 통학생")}
      {field("need", "무엇이 필요한가", "예: 기다리는 시간을 덜 불안하게 보내는 것")}
      {field("insight", "왜냐하면 (인사이트)", "5Whys의 가장 깊은 답")}
      {field("hmw_text", "HMW: 어떻게 하면 ~할 수 있을까?", "어떻게 하면 …할 수 있을까?")}
      {error && <p className="error">{error}</p>}
      <StuckHelp tools={DEFINE_TOOLS({ whys: () => onSection("whys"), eval: () => onSection("eval"), draft })} />
      {loading && <p className="muted small">초안 만드는 중…</p>}
      <div className="row">
        <button className="primary" disabled={!ready} onClick={save}>
          저장 (v{(versions[0]?.version ?? 0) + 1})
        </button>
      </div>
      {saved && (
        <div className="done">
          <p>🌿 문제 정의를 저장했어요. 이제 해결책을 키워 볼까요?</p>
          <button className="primary" onClick={onGoGrow}>
            해결책 찾으러 가기
          </button>
        </div>
      )}
      {versions.length > 1 && (
        <details className="versions">
          <summary className="muted small">이전 버전 {versions.length - 1}개</summary>
          {versions.slice(1).map((v) => (
            <p key={v.id} className="small">
              v{v.version} · {v.who}는 {v.need}이 필요하다. 왜냐하면 {v.insight} / {v.hmw_text}
            </p>
          ))}
        </details>
      )}
    </div>
  );
}
