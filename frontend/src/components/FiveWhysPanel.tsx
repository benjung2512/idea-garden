import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import QuestionBubble from "./QuestionBubble";
import type { Card, Cluster, FiveWhys, Question } from "../types";

const MAX = 5;

/** 묶음 하나에 대한 5Whys 대화. 이전 문답을 담아 다음 "왜"를 받는다. */
export default function FiveWhysPanel({
  cluster,
  cards,
  onBack,
}: {
  cluster: Cluster;
  cards: Card[];
  onBack?: () => void;
}) {
  const [state, setState] = useState<FiveWhys | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const inFlight = useRef(false);

  useEffect(() => {
    api.fiveWhys(cluster.id).then((s) => {
      setState(s);
      if (!s.done && !s.question) next();
    });
  }, [cluster.id]);

  async function next() {
    if (inFlight.current) return; // 같은 질문을 두 번 요청하지 않도록
    inFlight.current = true;
    setLoading(true);
    setError("");
    try {
      setState(await api.fiveWhysNext(cluster.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "질문을 가져오지 못했어요");
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  }

  function update(q: Question) {
    const prev = state?.history.find((x) => x.id === q.id);
    const wasOpen = !!prev && !prev.answer_text && prev.feedback !== "skip";
    const nowClosed = !!q.answer_text || q.feedback === "skip";
    setState((s) => {
      if (!s) return s;
      const history = s.history.map((x) => (x.id === q.id ? q : x));
      const depth = history.filter((x) => x.answer_text).length;
      return { ...s, history, depth, done: depth >= MAX };
    });
    // 열린 질문에 답하거나 건너뛰면 바로 다음 "왜" (좋아요/별로만 누른 경우는 제외)
    if (wasOpen && nowClosed) {
      const answered =
        (state?.history ?? []).filter((x) => x.answer_text && x.id !== q.id).length + (q.answer_text ? 1 : 0);
      if (answered < MAX) next();
    }
  }

  return (
    <section>
      {onBack && (
        <button className="link" onClick={onBack}>
          ← 묶음으로
        </button>
      )}
      <div className="whys-head">
        <h2>{cluster.name}</h2>
        <p>“{cluster.statement}”</p>
        <ul className="muted small">
          {cards.map((c) => (
            <li key={c.id}>{c.text}</li>
          ))}
        </ul>
        <div className="progress">
          {Array.from({ length: MAX }, (_, i) => (
            <span key={i} className={i < (state?.depth ?? 0) ? "on" : ""} />
          ))}
          <span className="muted small">{state?.depth ?? 0} / {MAX}</span>
        </div>
      </div>

      <div className="thread">
        {state?.history.map((q, i) => (
          <div key={q.id}>
            <p className="muted small">왜 {i + 1}</p>
            <QuestionBubble question={q} onChange={update} />
          </div>
        ))}
        {loading && <p className="muted small">신선이 생각하는 중…</p>}
        {error && <p className="error">{error}</p>}
        {state?.done && (
          <div className="done">
            <p>🌳 다섯 번의 “왜”를 모두 지났어요. 마지막 답이 이 묶음의 뿌리에 가까울 거예요.</p>
          </div>
        )}
      </div>
    </section>
  );
}
