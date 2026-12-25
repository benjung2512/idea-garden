import type { MapNode } from "./types";

export const foldedKey = (mapId: number) => `map-${mapId}-folded`;

/** 처음에 접어 둘 가지: 큰 가지 바로 아래 가운데 속이 더 있는 것. open(사용자가 고른 중점) 아래는 펼쳐 둔다. */
export function foldDeep(nodes: MapNode[], open?: string): number[] {
  const root = nodes.find((n) => n.parent_id === null);
  const mains = nodes.filter((n) => n.parent_id === root?.id && n.text !== open).map((n) => n.id);
  const parents = new Set(nodes.map((n) => n.parent_id));
  return nodes.filter((n) => n.parent_id !== null && mains.includes(n.parent_id) && parents.has(n.id)).map((n) => n.id);
}
