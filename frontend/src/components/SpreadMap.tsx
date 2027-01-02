import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type PointerEvent, type ReactNode } from "react";
import { boxOf, curve, spread, type Box, type NodeId, type Place, type Size, type SpreadNode } from "../spread";

const MIN = 0.3;
const MAX = 2;
const READABLE = 0.7; // 처음 열 때 이보다 작게 줄이지 않는다. 넘치면 가운데 주제부터 보인다
const EDGE = 16;
const BADGE = 32; // 가지 바깥쪽 접기 단추 자리
const TOP = 60; // 오른쪽 위 단추가 놓인 높이
const DRAG = 6; // 이만큼 움직여야 누른 것이 아니라 민 것으로 본다
const COLORS = 6; // styles.css의 .sm-c0 ~ .sm-c5
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/**
 * 가운데 주제에서 사방으로 퍼지는 맵. 한 손가락(마우스)으로 밀고 두 손가락(Ctrl+휠)으로 키운다.
 * 가지 모양은 node가 정하고, 여기서는 자리·선·접기·움직이기만 맡는다.
 */
export default function SpreadMap<N extends SpreadNode & { text: string }>({
  nodes,
  node,
  folded,
  onFold,
  at,
  covered = 0,
  inline = false,
  onList,
}: {
  nodes: N[];
  node: (n: N, depth: number) => ReactNode;
  folded?: Set<NodeId>;
  onFold?: (id: NodeId, shut: boolean) => void;
  at?: NodeId; // 고른 가지. 바뀌면 그 가지와 바로 아래가 보이게 옮긴다
  covered?: number; // 아래쪽 칸에 가려진 높이
  inline?: boolean; // 글 사이에 놓인 맵. 폭에 맞춰 아래 가지를 매달고, 다 보이면 밀기와 휠은 화면 넘기기에 쓴다
  onList: () => void;
}) {
  const kids = useMemo(() => {
    const k = new Map<NodeId | null, N[]>();
    nodes.forEach((n) => k.set(n.parent_id, [...(k.get(n.parent_id) ?? []), n]));
    return k;
  }, [nodes]);
  const shown = useMemo(() => {
    const walk = (n: N): N[] => [n, ...(folded?.has(n.id) ? [] : (kids.get(n.id) ?? []).flatMap(walk))];
    return (kids.get(null) ?? []).slice(0, 1).flatMap(walk);
  }, [kids, folded]);

  const canvas = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const els = useRef(new Map<NodeId, HTMLElement>());
  const view = useRef({ x: 0, y: 0, k: 1 });
  const [places, setPlaces] = useState<Map<NodeId, Place>>(new Map());
  const last = useRef(places);
  const now = useRef({ shown, at, covered });
  now.current = { shown, at, covered };

  const whole = useRef(0); // 글 사이의 맵이 다 보이는 크기

  function look(x: number, y: number, k: number, smooth = false) {
    view.current = { x, y, k };
    const s = stage.current!;
    s.style.transition = smooth ? "" : "none";
    s.style.transform = `translate(${x}px, ${y}px) scale(${k})`;
    if (inline) canvas.current!.style.touchAction = k <= whole.current ? "pan-y" : "none";
  }

  /** 가려지지 않은 자리 */
  const area = () => {
    const c = canvas.current!;
    return { w: c.clientWidth, h: Math.max(80, c.clientHeight - now.current.covered - TOP) };
  };

  function fit(least: number, smooth = false) {
    const a = area();
    const b = boxOf(last.current.values());
    if (onFold) (b.left -= BADGE), (b.right += BADGE);
    const k = clamp(Math.min((a.w - (inline ? EDGE : EDGE * 2)) / (b.right - b.left), (a.h - EDGE * 2) / (b.bottom - b.top)), least, 1);
    if (inline) whole.current = k * (b.right - b.left) <= a.w && k * (b.bottom - b.top) <= a.h ? k : 0;
    const mid = (lo: number, hi: number, room: number) => room / 2 - ((hi - lo) * k <= room - EDGE ? ((lo + hi) / 2) * k : 0);
    look(mid(b.left, b.right, a.w), TOP + mid(b.top, b.bottom, a.h), k, smooth);
  }

  /** box가 보일 만큼만 옮긴다. 다 안 들어가면 main(고른 가지)을 안쪽 끝에 두고 바깥쪽을 보여 준다 */
  function reveal(box: Box, main: Place, readable = false) {
    const a = area();
    let { x, y, k } = view.current;
    if (readable && k < READABLE) {
      // 전체를 작게 보다가 가지를 고르면 글이 읽히게 키운다
      x += main.x * (k - 1);
      y += main.y * (k - 1);
      k = 1;
    }
    const shift = (lo: number, hi: number, pan: number, room: number) =>
      lo * k + pan < EDGE ? EDGE - lo * k : hi * k + pan > room - EDGE ? room - EDGE - hi * k : pan;
    const fits = (lo: number, hi: number, room: number) => (hi - lo) * k <= room - EDGE * 2;
    const nx = fits(box.left, box.right, a.w) ? shift(box.left, box.right, x, a.w) : main.side === 1 ? EDGE - box.left * k : a.w - EDGE - box.right * k;
    const ny = fits(box.top, box.bottom, a.h) ? TOP + shift(box.top, box.bottom, y - TOP, a.h) : TOP + a.h / 2 - main.y * k;
    if (nx !== view.current.x || ny !== view.current.y || k !== view.current.k) look(nx, ny, k, true);
  }

  /** 고른 가지와 바로 보이는 아래 가지 */
  function family(id: NodeId): Place[] {
    const all = new Set([id]);
    now.current.shown.forEach((n) => n.parent_id !== null && all.has(n.parent_id) && all.add(n.id));
    return [...all].flatMap((x) => last.current.get(x) ?? []);
  }

  function arrange(moved: boolean) {
    const sizes = new Map<NodeId, Size>();
    now.current.shown.forEach((n) => {
      const el = els.current.get(n.id);
      if (el) sizes.set(n.id, { w: el.offsetWidth, h: el.offsetHeight });
    });
    const before = last.current;
    const next = spread(now.current.shown, sizes, inline);
    if (inline) {
      const same = next.size === before.size && [...next].every(([id, p]) => Object.is(before.get(id)?.x, p.x) && before.get(id)?.y === p.y);
      if (same) return; // 적는 동안 보던 자리를 흔들지 않는다
      last.current = next;
      setPlaces(next);
      const b = boxOf(next.values());
      const c = canvas.current!;
      const k = clamp((c.clientWidth - EDGE) / (b.right - b.left), READABLE, 1);
      c.style.height = `${Math.min((b.bottom - b.top) * k + EDGE * 2 + 2, 560) + TOP}px`;
      return fit(READABLE);
    }
    last.current = next;
    setPlaces(next);
    if (!before.size) return fit(READABLE);
    // 자리가 다시 잡혀도 고른 가지는 화면에서 그대로 있게 한다
    const held = now.current.at ?? now.current.shown[0]?.id;
    const was = held !== undefined && before.get(held);
    const is = held !== undefined && next.get(held);
    const { x, y, k } = view.current;
    if (was && is) look(x + (was.x - is.x) * k, y + (was.y - is.y) * k, k);
    if (!moved || !is) return;
    const fresh = [...next].filter(([id]) => !before.has(id)).map(([, p]) => p);
    if (fresh.length === 1) reveal(boxOf(fresh), fresh[0]); // 방금 더한 가지
    else if (now.current.at !== undefined && is.depth > 0) reveal(boxOf(family(now.current.at)), is);
  }

  useLayoutEffect(() => arrange(true), [shown]); // eslint-disable-line react-hooks/exhaustive-deps

  // 글꼴이 늦게 오거나 글이 바뀌면 크기를 다시 잰다
  useEffect(() => {
    const ro = new ResizeObserver(() => {
      const off = now.current.shown.some((n) => {
        const el = els.current.get(n.id);
        const p = last.current.get(n.id);
        return el && p && (el.offsetWidth !== p.w || el.offsetHeight !== p.h);
      });
      if (off) arrange(false);
    });
    els.current.forEach((el) => ro.observe(el));
    return () => ro.disconnect();
  }, [shown]); // eslint-disable-line react-hooks/exhaustive-deps

  const seen = useRef(false);
  useEffect(() => {
    if (!seen.current) {
      seen.current = true; // 처음 자리는 arrange가 잡았다
      return;
    }
    const p = at !== undefined && last.current.get(at);
    if (p) reveal(p.depth ? boxOf(family(at!)) : boxOf([p]), p, p.depth > 0);
  }, [at]); // eslint-disable-line react-hooks/exhaustive-deps

  // 화면을 돌리거나 자판·아래쪽 칸이 커져도 고른 가지는 보이게. 아직 움직이지 않았으면 처음 자리를 다시 잡는다
  const touched = useRef(false);
  useEffect(() => {
    const again = () => {
      if (!last.current.size) return;
      if (!touched.current) return fit(READABLE);
      const p = last.current.get(now.current.at ?? now.current.shown[0]?.id);
      if (p && now.current.at !== undefined) reveal(boxOf([p]), p);
    };
    again();
    const ro = new ResizeObserver(again);
    ro.observe(canvas.current!);
    return () => ro.disconnect();
  }, [covered]); // eslint-disable-line react-hooks/exhaustive-deps

  /** 화면의 (px, py)에 있는 곳을 붙잡고 키우거나 줄인다 */
  function zoom(by: number, px: number, py: number, smooth = false) {
    touched.current = true;
    const { x, y, k } = view.current;
    const to = clamp(k * by, MIN, MAX);
    look(px - ((px - x) * to) / k, py - ((py - y) * to) / k, to, smooth);
  }

  const step = (by: number) => {
    const a = area();
    zoom(by, a.w / 2, TOP + a.h / 2, true);
  };

  useEffect(() => {
    const c = canvas.current!;
    const on = (e: WheelEvent) => {
      const pinch = e.ctrlKey || e.metaKey;
      if (inline && !pinch) return;
      e.preventDefault();
      const r = c.getBoundingClientRect();
      const px = e.deltaMode === 1 ? 16 : 1; // 줄 단위로 주는 브라우저
      if (pinch) return zoom(Math.exp(-clamp(e.deltaY * px, -60, 60) * 0.008), e.clientX - r.left, e.clientY - r.top);
      touched.current = true;
      const { x, y, k } = view.current;
      look(x - e.deltaX * px, y - e.deltaY * px, k);
    };
    c.addEventListener("wheel", on, { passive: false });
    return () => c.removeEventListener("wheel", on);
  }, [inline]); // eslint-disable-line react-hooks/exhaustive-deps

  const fingers = useRef(new Map<number, { x: number; y: number }>());
  const dragging = useRef(false);

  function down(e: PointerEvent) {
    if (e.button !== 0) return;
    if (!fingers.current.size) dragging.current = false;
    fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
  }
  function move(e: PointerEvent) {
    const was = fingers.current.get(e.pointerId);
    if (!was) return;
    const two = fingers.current.size === 2;
    if (!dragging.current && !two && Math.hypot(e.clientX - was.x, e.clientY - was.y) < DRAG) return;
    if (!dragging.current) {
      dragging.current = true;
      touched.current = true;
      // 여기서 붙잡아야 손가락이 맵 밖으로 나가도 이어지고, 그냥 누른 것은 가지로 간다
      fingers.current.forEach((_, id) => canvas.current!.setPointerCapture(id));
    }
    const to = { x: e.clientX, y: e.clientY };
    const other = two && [...fingers.current].find(([id]) => id !== e.pointerId)![1];
    fingers.current.set(e.pointerId, to);
    const { x, y, k } = view.current;
    if (!other) {
      if (fingers.current.size === 1) look(x + to.x - was.x, y + to.y - was.y, k);
      return;
    }
    const r = canvas.current!.getBoundingClientRect();
    look(x + (to.x - was.x) / 2, y + (to.y - was.y) / 2, k);
    const gap = Math.hypot(was.x - other.x, was.y - other.y) || 1;
    zoom(Math.hypot(to.x - other.x, to.y - other.y) / gap, (to.x + other.x) / 2 - r.left, (to.y + other.y) / 2 - r.top);
  }
  function up(e: PointerEvent) {
    fingers.current.delete(e.pointerId);
    if (!fingers.current.size) setTimeout(() => (dragging.current = false)); // 민 뒤에 따라오는 click은 아래에서 막는다
  }

  const place = (id: NodeId): CSSProperties => {
    const p = places.get(id);
    return p ? { left: p.x - p.w / 2, top: p.y - p.h / 2 } : { left: 0, top: 0, visibility: "hidden" };
  };
  const color = (p?: Place) => (p && p.main >= 0 ? ` sm-c${p.main % COLORS}` : "");

  const branch = (n: N, depth: number): ReactNode => {
    const cs = kids.get(n.id) ?? [];
    const shut = !!folded?.has(n.id);
    const p = places.get(n.id);
    return (
      <li key={n.id} className={color(p)}>
        <div
          className={`sm-node d${Math.min(depth, 3)}`}
          style={place(n.id)}
          ref={(el) => {
            if (el) els.current.set(n.id, el);
            return () => void els.current.delete(n.id);
          }}
        >
          {node(n, depth)}
        </div>
        {p && onFold && cs.length > 0 && depth > 0 && (
          <button
            className="sm-fold"
            style={{ left: p.x + p.side * (p.w / 2 + 16), top: p.y }}
            aria-expanded={!shut}
            aria-label={shut ? `${n.text} 펼치기, 가지 ${cs.length}개` : `${n.text} 접기`}
            onClick={() => {
              touched.current = true;
              onFold(n.id, !shut);
            }}
          >
            <span>{shut ? cs.length : "−"}</span>
          </button>
        )}
        {cs.length > 0 && !shut && <ul>{cs.map((c) => branch(c, depth + 1))}</ul>}
      </li>
    );
  };

  return (
    <div
      ref={canvas}
      className={`sm-canvas${inline ? " inline" : ""}`}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
      onPointerCancel={up}
      onClickCapture={(e) => {
        if (dragging.current) e.stopPropagation();
        else touched.current = true;
      }}
      onFocus={(e) => {
        // 자판으로 옮겨 다닐 때 화면 밖 가지도 보이게
        if (!e.target.matches(":focus-visible")) return;
        const id = [...els.current].find(([, el]) => el.contains(e.target))?.[0];
        const p = id !== undefined && last.current.get(id);
        if (p) reveal(boxOf([p]), p);
      }}
    >
      <div ref={stage} className="sm-stage">
        <svg className="sm-lines" aria-hidden="true">
          {shown.map((n) => {
            const to = places.get(n.id);
            const from = n.parent_id !== null && places.get(n.parent_id);
            return to && from && <path key={n.id} className={`d${Math.min(to.depth, 3)}${color(to)}`} d={curve(from, to, inline)} />;
          })}
        </svg>
        <ul>{shown[0] && branch(shown[0], 0)}</ul>
      </div>
      <div className="sm-tools" onPointerDown={(e) => e.stopPropagation()}>
        <button aria-label="크게" onClick={() => step(1.3)}>
          ＋
        </button>
        <button aria-label="작게" onClick={() => step(1 / 1.3)}>
          −
        </button>
        <button onClick={() => fit(MIN, true)}>전체</button>
        <button onClick={onList}>목록</button>
      </div>
    </div>
  );
}
