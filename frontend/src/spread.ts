/** 사방으로 퍼지는 맵의 자리 계산. 화면 없이 크기만 받아 가운데 주제가 (0, 0)인 자리를 돌려준다. */
export type NodeId = number | string;
export interface SpreadNode {
  id: NodeId;
  parent_id: NodeId | null;
}
export interface Size {
  w: number;
  h: number;
}
export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}
/** x, y는 상자의 가운데. side는 가운데 주제에서 뻗는 쪽(오른쪽 1, 왼쪽 -1), main은 몇 번째 큰 가지에 드는지 */
export interface Place extends Size {
  x: number;
  y: number;
  side: 1 | -1;
  depth: number;
  main: number;
}

const AROUND = 34; // 가운데 주제와 큰 가지 사이
const OUT = 44; // 가지와 그 아래 가지 사이 (접기 단추가 들어간다)
const MAIN_GAP = 26;
const GAP = 10;
const MIN_SPAN = 250; // 큰 가지가 적어도 위아래로 벌어져 사방으로 보이게
const INDENT = 14; // 아래로 매달 때 들여 놓는 만큼
const MIDDLE = 12; // 주제 위아래에 온 큰 가지가 왼쪽·오른쪽끼리 닿지 않게

/**
 * 큰 가지는 오른쪽 위부터 시계 방향으로 주제를 둘러싼다. 접고 펴도 좌우가 바뀌지 않게 가지 수로만 나눈다.
 * 한쪽 안에서는 가지마다 위아래 자리를 따로 차지하고 두 쪽은 가운데 선을 넘지 않아서, 글이 길어도 겹치지 않는다.
 * hang이면 아래 가지를 바깥쪽이 아니라 큰 가지 밑에 매달고, 큰 가지는 주제 위아래 네 귀퉁이에 놓는다. 폭이 좁은 자리에서 모두 보인다.
 */
export function spread(nodes: SpreadNode[], sizes: Map<NodeId, Size>, hang = false): Map<NodeId, Place> {
  const kids = new Map<NodeId | null, NodeId[]>();
  nodes.forEach((n) => kids.set(n.parent_id, [...(kids.get(n.parent_id) ?? []), n.id]));
  const size = (id: NodeId) => sizes.get(id) ?? { w: 0, h: 0 };
  const under = (id: NodeId | null) => kids.get(id) ?? [];
  const places = new Map<NodeId, Place>();
  const root = under(null)[0];
  if (root === undefined) return places;
  places.set(root, { ...size(root), x: 0, y: 0, side: 1, depth: 0, main: -1 });

  const talls = new Map<NodeId, number>();
  const stack = (ids: NodeId[]): number => ids.reduce<number>((sum, id) => sum + tall(id), 0) + GAP * Math.max(0, ids.length - 1);
  function tall(id: NodeId): number {
    let t = talls.get(id);
    if (t === undefined) talls.set(id, (t = Math.max(size(id).h, stack(under(id)))));
    return t;
  }
  /** 안쪽 끝이 가운데에서 inner만큼 떨어진 곳에 놓고, 아래 가지는 바깥쪽에 쌓는다 */
  function put(id: NodeId, inner: number, y: number, side: 1 | -1, depth: number, main: number) {
    const s = size(id);
    places.set(id, { ...s, x: side * (inner + s.w / 2), y, side, depth, main });
    let top = y - stack(under(id)) / 2;
    for (const k of under(id)) {
      put(k, inner + s.w + OUT, top + tall(k) / 2, side, depth + 1, main);
      top += tall(k) + GAP;
    }
  }

  const mains = under(root);
  const half = Math.ceil(mains.length / 2);
  if (hang) {
    const sub = (id: NodeId): number => size(id).h + under(id).reduce<number>((t, k) => t + GAP + sub(k), 0);
    const drop = (id: NodeId, inner: number, top: number, side: 1 | -1, depth: number, main: number) => {
      const s = size(id);
      places.set(id, { ...s, x: side * (inner + s.w / 2), y: top + s.h / 2, side, depth, main });
      let y = top + s.h + GAP;
      for (const k of under(id)) {
        drop(k, inner + INDENT, y, side, depth + 1, main);
        y += sub(k) + GAP;
      }
    };
    const clear = size(root).h / 2 + MAIN_GAP;
    for (const side of [1, -1] as const) {
      const ids = side === 1 ? mains.slice(0, half) : mains.slice(half).reverse();
      const above = side === 1 ? Math.ceil(ids.length / 2) : Math.floor(ids.length / 2);
      let y = -clear + GAP;
      for (const id of ids.slice(0, above).reverse()) {
        y -= sub(id) + GAP;
        drop(id, MIDDLE, y, side, 1, mains.indexOf(id));
      }
      y = clear;
      for (const id of ids.slice(above)) {
        drop(id, MIDDLE, y, side, 1, mains.indexOf(id));
        y += sub(id) + GAP;
      }
    }
    return places;
  }
  const ring = size(root).w / 2 + AROUND;
  for (const side of [1, -1] as const) {
    const ids = side === 1 ? mains.slice(0, half) : mains.slice(half).reverse();
    const sum = ids.reduce<number>((t, id) => t + tall(id), 0);
    const gap = ids.length > 1 ? Math.max(MAIN_GAP, (MIN_SPAN - sum) / (ids.length - 1)) : 0;
    const span = sum + gap * Math.max(0, ids.length - 1);
    let top = -span / 2;
    for (const id of ids) {
      const y = top + tall(id) / 2;
      // 주제 옆이면 비켜서고, 위아래로 벗어날수록 둥글게 안쪽으로 들어온다
      const beside = Math.abs(y) - size(id).h / 2 < size(root).h / 2 + MIDDLE;
      const round = ring * Math.sqrt(Math.max(0, 1 - (y / (span / 2)) ** 2));
      put(id, beside ? ring : Math.max(MIDDLE, round), y, side, 1, mains.indexOf(id));
      top += tall(id) + gap;
    }
  }
  return places;
}

export function boxOf(places: Iterable<Place>): Box {
  const b = { left: Infinity, top: Infinity, right: -Infinity, bottom: -Infinity };
  for (const p of places) {
    b.left = Math.min(b.left, p.x - p.w / 2);
    b.right = Math.max(b.right, p.x + p.w / 2);
    b.top = Math.min(b.top, p.y - p.h / 2);
    b.bottom = Math.max(b.bottom, p.y + p.h / 2);
  }
  return b;
}

/** 위 가지에서 아래 가지로 잇는 곡선 */
export function curve(from: Place, to: Place, hang = false): string {
  const x = to.x - (to.side * to.w) / 2;
  if (from.depth === 0) return `M0 0C${x * 0.15} ${to.y * 0.75} ${x * 0.45} ${to.y} ${x} ${to.y}`;
  if (hang) {
    const down = x - to.side * INDENT * 0.5;
    return `M${down} ${from.y + from.h / 2}V${to.y - 8}Q${down} ${to.y} ${x} ${to.y}`;
  }
  const x0 = from.x + (to.side * from.w) / 2;
  const mid = (x0 + x) / 2;
  return `M${x0} ${from.y}C${mid} ${from.y} ${mid} ${to.y} ${x} ${to.y}`;
}
