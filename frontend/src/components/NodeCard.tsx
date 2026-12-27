import type { MapNode } from "../types";
import NoteText from "./NoteText";

/** 고른 가지의 세부 내용: 핵심 내용, 세부 아이디어, 원문 한 마디. 크게 보면 원문 전체가 나온다. */
export default function NodeCard({
  node,
  from,
  sorting,
  wide,
  busy,
  onWide,
  onAdd,
  onDrop,
}: {
  node: MapNode;
  /** 원문이 무엇인지: "원본 대화" | "원본 글" */
  from: string;
  /** AI가 정리하는 중 */
  sorting: boolean;
  wide: boolean;
  busy: boolean;
  onWide: () => void;
  onAdd: () => void;
  onDrop: (point: string) => void;
}) {
  const d = node.detail;
  const more = !!d || !!node.note;
  return (
    <div className="node-card">
      <div className="node-head">
        <h3>{node.text}</h3>
        {more && (
          <button className="node-wide" aria-label={wide ? "작게 보기" : "크게 보기"} onClick={onWide}>
            <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              {wide ? <path d="M15 3l-4.5 4.5M10.5 4v3.5H14M3 15l4.5-4.5M4 10.5h3.5V14" /> : <path d="M10.5 7.5L15 3M11 3h4v4M7.5 10.5L3 15M7 15H3v-4" />}
            </svg>
          </button>
        )}
      </div>
      <div className="node-body">
        {d?.core && (
          <>
            <h4>핵심 내용</h4>
            <p>{d.core}</p>
          </>
        )}
        {d && d.points.length > 0 && (
          <>
            <h4>세부 아이디어</h4>
            <ul>
              {d.points.map((p) => (
                <li key={p.text}>
                  <span>{p.text}</span>
                  {wide && (
                    <button className="x" aria-label={`${p.text} 빼기`} disabled={busy} onClick={() => onDrop(p.text)}>
                      ×
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </>
        )}
        {sorting && node.note && (
          <p className="muted small" role="status">
            핵심만 정리하는 중이에요…
          </p>
        )}
        {node.note && (wide || d?.quote) && (
          <div className="node-origin">
            <p className="muted small">{from}</p>
            {wide ? <NoteText note={node.note} /> : <blockquote>“{d!.quote}”</blockquote>}
          </div>
        )}
      </div>
      <button className="link small node-add" onClick={onAdd}>
        + 내용 추가
      </button>
    </div>
  );
}
