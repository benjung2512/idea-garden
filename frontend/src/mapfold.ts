import type { MapNode } from "./types";

export const foldedKey = (mapId: number) => `map-${mapId}-folded`;

/** 처음에 접어 둘 가지: 큰 가지 바로 아래 가운데 속이 더 있는 것. open(사용자가 고른 중점) 아래는 펼쳐 둔다. */
export function foldDeep(nodes: MapNode[], open?: string): number[] {
  const root = nodes.find((n) => n.parent_id === null);
  const mains = nodes.filter((n) => n.parent_id === root?.id && n.text !== open).map((n) => n.id);
  const parents = new Set(nodes.map((n) => n.parent_id));
  return nodes.filter((n) => n.parent_id !== null && mains.includes(n.parent_id) && parents.has(n.id)).map((n) => n.id);
}

export type Kids = Map<number | null, MapNode[]>;

export function kidsOf(nodes: MapNode[]): Kids {
  const k: Kids = new Map();
  nodes.forEach((n) => k.set(n.parent_id, [...(k.get(n.parent_id) ?? []), n]));
  return k;
}

/** 이 가지 아래 전부, 보이는 순서대로 */
export function below(kids: Kids, id: number): MapNode[] {
  return (kids.get(id) ?? []).flatMap((n) => [n, ...below(kids, n.id)]);
}

/** 한 번에 카드로 가져갈 생각 수. 이보다 많으면 다음 단계에서 다 살펴보기 어렵다 */
export const CARRY_MAX = 10;

/** 큰 가지 하나에서 카드가 될 생각들과 깊이. AI가 한 말은 직접 고를 때만 가져가고, 아래에 내 생각이 없으면 큰 가지 자신을 가져간다. */
export function ideasOf(kids: Kids, main: MapNode): { node: MapNode; depth: number }[] {
  const walk = (id: number, depth: number): { node: MapNode; depth: number }[] =>
    (kids.get(id) ?? []).flatMap((node) => [{ node, depth }, ...walk(node.id, depth + 1)]);
  const mine = walk(main.id, 1).filter((x) => x.node.source !== "ai");
  return mine.length ? mine : [{ node: main, depth: 1 }];
}

/** 고른 큰 가지들에서 골고루, 큰 이야기(위쪽 가지)부터 most개까지 */
export function pickIdeas(kids: Kids, mains: MapNode[], most = CARRY_MAX): number[] {
  const all = mains.flatMap((m, order) => {
    const seen = new Map<number, number>();
    return ideasOf(kids, m).map(({ node, depth }) => {
      const nth = seen.get(depth) ?? 0;
      seen.set(depth, nth + 1);
      return { id: node.id, depth, nth, order };
    });
  });
  return all
    .sort((a, b) => a.depth - b.depth || a.nth - b.nth || a.order - b.order)
    .slice(0, most)
    .map((x) => x.id);
}
