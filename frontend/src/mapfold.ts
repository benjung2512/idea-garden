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
