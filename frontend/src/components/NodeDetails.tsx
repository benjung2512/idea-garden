import type { MapNode } from "../types";
import NoteText from "./NoteText";

/** 가지의 세부 내용: 핵심 내용, 세부 아이디어, 바탕이 된 원문 한 마디. 원문 전체는 눌러서 펼친다. */
export default function NodeDetails({ node, from, sorting }: { node: MapNode; from: string; sorting: boolean }) {
  const d = node.detail;
  const whole = node.note && <NoteText note={node.note} />;
  if (!d) return <div className="node-details small">{whole}</div>;
  return (
    <div className="node-details small">
      {d.core && (
        <>
          <h4>핵심 내용</h4>
          <p>{d.core}</p>
        </>
      )}
      {d.points.length > 0 && (
        <>
          <h4>세부 아이디어</h4>
          <ul>
            {d.points.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </>
      )}
      {sorting && (
        <p className="muted" role="status">
          핵심만 정리하는 중이에요…
        </p>
      )}
      <div className="node-origin">
        {d.quote && (
          <>
            <p className="muted">{from}</p>
            <blockquote>“{d.quote}”</blockquote>
          </>
        )}
        <details>
          <summary className="muted">{from} 전체 보기</summary>
          {whole}
        </details>
      </div>
    </div>
  );
}
