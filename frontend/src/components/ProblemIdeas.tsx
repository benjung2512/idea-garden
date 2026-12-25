import { useEffect, useState } from "react";
import { api } from "../api";
import type { MapNode, MapProblem, MapProblems, Mindmap } from "../types";
import TopicAbout from "./TopicAbout";

// 뒤로 갔다 와도 같은 것을 다시 묻지 않는다
const seen = new Map<string, MapProblems>();

/** 고른 주제 설명, 그리고 고른 가지에서 나온 문제 문장 몇 개. 누르면 입력칸에 채워진다. 나오지 않으면 다른 주제의 완성된 문장을 보여 준다. */
export default function ProblemIdeas({
  map,
  topic,
  keep,
  chosen,
  onPick,
}: {
  map: Mindmap;
  topic: MapNode;
  keep: number[];
  chosen: string;
  onPick: (p: MapProblem) => void;
}) {
  const key = `${map.id}/${topic.id}/${[...keep].sort((a, b) => a - b).join()}`;
  const [got, setGot] = useState(seen.get(key) ?? null);
  const [allowed, setAllowed] = useState(false);

  useEffect(() => {
    if (got && !(got.needs_ok && allowed)) return;
    let here = true;
    setGot(null);
    api
      .mapProblems(map.id, { node_id: topic.id, keep_ids: keep, use_ai: allowed })
      .then((r) => {
        if (r.problems.length || r.needs_ok) seen.set(key, r);
        if (here) setGot(r);
      })
      .catch(() => here && setGot({ about: null, problems: [], needs_ok: false }));
    return () => {
      here = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, allowed]);

  const about = <TopicAbout map={map} topic={topic} keep={keep} about={got?.about ?? null} />;
  if (!got)
    return (
      <>
        {about}
        <p className="muted small" role="status">
          고른 생각에서 문제 문장을 찾고 있어요. 먼저 적어도 돼요.
        </p>
      </>
    );
  return (
    <>
      {about}
      {examples(got)}
    </>
  );

  function examples(got: MapProblems) {
    if (got.problems.length)
      return (
        <div className="examples">
          <p className="muted small">내 마인드맵에서 찾은 문제예요. 누르면 아래 칸에 들어가고, 고쳐 쓸 수 있어요.</p>
          {got.problems.map((p) => (
            <button key={p.hmw} type="button" className="example" aria-pressed={chosen === p.hmw} onClick={() => onPick(p)}>
              {p.hmw}
            </button>
          ))}
        </div>
      );
    return (
      <div className="examples">
        <p className="muted small">
          다른 주제로 쓴 예: <span className="ink">어떻게 하면 퇴근이 늦은 자취생이 사 둔 채소를 버리지 않고 다 먹을 수 있을까?</span>
        </p>
        {got.needs_ok && (
          <button type="button" className="example" onClick={() => setAllowed(true)}>
            내 마인드맵에서 문제 문장 찾아보기
            <br />
            <span className="muted">고른 생각 일부가 외부 AI(Google, OpenAI)로 가요. 공개 전 글이면 직접 적어 주세요.</span>
          </button>
        )}
      </div>
    );
  }
}
