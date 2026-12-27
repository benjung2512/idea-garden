import type { MapNode, Mindmap } from "../types";

const FIRST = 3; // 설명 문장이 없을 때 바로 보여 줄 생각 수

/** 가지에 딸린 글에서 문장인 첫 줄. 없으면 이름을 되풀이하지 않는 첫 줄 */
function detail(n: MapNode): string {
  const lines = (n.note ?? "").split("\n").map((x) => x.replace(/^[\s\-*•]+/, "").trim());
  const said = lines.filter((x) => x && x !== n.text);
  return said.find((x) => /[다요까][.!?]?$/.test(x)) ?? said[0] ?? "";
}

/** 문제를 적기 전에, 고른 주제가 어떤 내용이었는지 맵에 있는 말로 떠올리게 한다. */
export default function TopicAbout({ map, topic, keep, about }: { map: Mindmap; topic: MapNode; keep: number[]; about: string | null }) {
  const ideas = map.nodes.filter((n) => keep.includes(n.id));
  const row = (n: MapNode) => (
    <li key={n.id}>
      <b>{n.text}</b>
      {detail(n) && <span className="topic-detail">{detail(n)}</span>}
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
