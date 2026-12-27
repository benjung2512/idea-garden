import type { MapNode, Mindmap } from "../types";

const FIRST = 3; // 설명 문장이 없을 때 바로 보여 줄 생각 수

/** 문제를 적기 전에, 고른 주제가 어떤 내용이었는지 맵에 있는 말로 떠올리게 한다. */
export default function TopicAbout({ map, topic, keep, about }: { map: Mindmap; topic: MapNode; keep: number[]; about: string | null }) {
  const ideas = map.nodes.filter((n) => keep.includes(n.id));
  const row = (n: MapNode) => (
    <li key={n.id}>
      <b>{n.text}</b>
      {n.detail?.core && <span className="topic-detail">{n.detail.core}</span>}
    </li>
  );
  const shown = about ? [] : ideas.slice(0, FIRST);
  const rest = ideas.slice(shown.length);
  return (
    <section className="topic-about" aria-label="고른 주제">
      <p className="muted small">고른 주제</p>
      <p className="topic-name">{topic.text}</p>
      {about && <p>{about}</p>}
      {shown.length > 0 && <ul>{shown.map(row)}</ul>}
      {rest.length > 0 && (
        <details>
          <summary>{shown.length ? `고른 생각 ${rest.length}개 더 보기` : `고른 생각 ${rest.length}개 보기`}</summary>
          <ul>{rest.map(row)}</ul>
        </details>
      )}
    </section>
  );
}
