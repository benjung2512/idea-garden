import { useMemo, useState, type ReactNode } from "react";
import type { MapNode } from "../types";
import { Focus } from "./Focus";
import { CARRY_MAX, ideasOf, kidsOf, pickIdeas } from "../mapfold";

/**
 * 마인드맵에서 카드로 다룰 생각 고르기. 먼저 큰 가지만 고르면 그 안에서 열 개 안팎을 골라 주고,
 * 원하면 하나씩 고친다. 고르지 않은 생각은 맵에 그대로 있다.
 */
export default function MapPicker({
  nodes,
  topic,
  kicker,
  selected,
  locked = [],
  startWith,
  button,
  busy = false,
  error,
  links,
  onDone,
}: {
  nodes: MapNode[];
  topic: MapNode;
  kicker: ReactNode;
  selected: number[];
  /** 이미 쓰고 있어 뺄 수 없는 생각 */
  locked?: number[];
  startWith: "parts" | "each";
  button: (ids: number[]) => string;
  busy?: boolean;
  error?: ReactNode;
  links?: ReactNode;
  onDone: (ids: number[]) => void;
}) {
  const kids = useMemo(() => kidsOf(nodes), [nodes]);
  const mains = kids.get(topic.id) ?? [];
  const [step, setStep] = useState(startWith);
  const [parts, setParts] = useState<number[]>([]);
  const [ids, setIds] = useState<number[]>(selected);

  const flip = (xs: number[], id: number) => (xs.includes(id) ? xs.filter((x) => x !== id) : [...xs, id]);
  const fromParts = [...new Set([...locked, ...pickIdeas(kids, mains.filter((m) => parts.includes(m.id)))])];
  const full = ids.length >= CARRY_MAX;

  if (step === "parts")
    return (
      <Focus
        kicker={kicker}
        title="어떤 부분을 다뤄 볼까요?"
        sub={`한두 개만 골라도 돼요. 고른 부분에서 생각을 ${CARRY_MAX}개까지 카드로 가져가고, 나머지는 마인드맵에 그대로 있어요.`}
        links={
          <>
            <button
              className="link small"
              onClick={() => {
                if (parts.length) setIds(fromParts);
                setStep("each");
              }}
            >
              하나씩 고르기
            </button>
            {links}
          </>
        }
      >
        <div className="mm-picks">
          {mains.map((m) => (
            <label key={m.id} className="check">
              <input type="checkbox" checked={parts.includes(m.id)} onChange={() => setParts((xs) => flip(xs, m.id))} />
              <span>
                {m.text} <span className="muted small">· 생각 {ideasOf(kids, m).length}개</span>
              </span>
            </label>
          ))}
        </div>
        {error}
        <button className="primary wide" disabled={busy || !parts.length} onClick={() => onDone(fromParts)}>
          {parts.length ? button(fromParts) : "다룰 부분을 골라 주세요"}
        </button>
      </Focus>
    );

  const row = (n: MapNode, depth: number): ReactNode[] => {
    const stuck = locked.includes(n.id);
    const on = ids.includes(n.id) || stuck;
    return [
      <label key={n.id} className={`check${depth ? "" : " mm-pick-main"}`} style={{ paddingLeft: depth * 20 }}>
        <input type="checkbox" checked={on} disabled={stuck || (full && !on)} onChange={() => setIds((xs) => flip(xs, n.id))} />
        <span>
          {n.text} {n.source === "ai" && <span className="badge">AI가 한 말</span>}
          {stuck && <span className="muted small">· 이미 쓰고 있어요</span>}
        </span>
      </label>,
      ...(kids.get(n.id) ?? []).flatMap((c) => row(c, depth + 1)),
    ];
  };
  return (
    <Focus
      kicker={kicker}
      title="어떤 생각을 다룰까요?"
      sub={
        ids.length > CARRY_MAX
          ? `지금 ${ids.length}개예요. ${CARRY_MAX}개 안팎으로 줄이면 살펴보기 편해요. 뺀 생각은 마인드맵에 그대로 있어요.`
          : `${CARRY_MAX}개까지 고를 수 있어요 (지금 ${ids.length}개). 고르지 않은 생각은 마인드맵에 그대로 있어요.`
      }
      links={
        <>
          {mains.length > 1 && (
            <button className="link small" onClick={() => setStep("parts")}>
              큰 부분으로 고르기
            </button>
          )}
          <button className="link small" onClick={() => setIds(locked)}>
            모두 빼기
          </button>
          {links}
        </>
      }
    >
      <div className="mm-picks">{mains.flatMap((m) => row(m, 0))}</div>
      {error}
      <button className="primary wide" disabled={busy} onClick={() => onDone(ids)}>
        {button(ids)}
      </button>
    </Focus>
  );
}
