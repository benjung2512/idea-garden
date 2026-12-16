import { useState } from "react";
import { api } from "../api";
import type { FeedItem } from "../types";

/** 정보 피드 사례 하나. 누르면 해결 방식이 펼쳐지고(open), 도움 여부를 남길 수 있다. */
export default function FeedCard({
  item,
  context,
}: {
  item: FeedItem;
  context: { type: "definition" | "browse"; id?: number };
}) {
  const [open, setOpen] = useState(false);
  const [voted, setVoted] = useState<"helpful" | "not_helpful" | null>(null);

  function toggle() {
    if (!open) api.feedReact(item.id, "open", context.type, context.id);
    setOpen(!open);
  }
  function vote(v: "helpful" | "not_helpful") {
    setVoted(v);
    api.feedReact(item.id, v, context.type, context.id);
  }

  return (
    <div className="feed-card">
      <button className="feed-head" onClick={toggle} aria-expanded={open}>
        <span className="badges">
          {item.is_mock && <span className="badge">예시 사례</span>}
          {item.tags.map((t) => (
            <span key={t} className="muted small">
              #{t}
            </span>
          ))}
        </span>
        <strong>{item.title}</strong>
        <span className="feed-problem">{item.problem}</span>
      </button>
      {open && (
        <div className="feed-body">
          <p>
            <span className="feed-label">이렇게 풀었어요</span>
            {item.solution}
          </p>
          {item.source_url && (
            <a className="link small" href={item.source_url} target="_blank" rel="noreferrer">
              출처 보기
            </a>
          )}
          <div className="row">
            <button className={`ghost ${voted === "helpful" ? "on" : ""}`} disabled={!!voted} onClick={() => vote("helpful")}>
              도움이 됐어요
            </button>
            <button className="link" disabled={!!voted} onClick={() => vote("not_helpful")}>
              별로예요
            </button>
            {voted && <span className="muted small">고마워요. 더 나은 사례를 모을 때 참고할게요.</span>}
          </div>
        </div>
      )}
    </div>
  );
}
