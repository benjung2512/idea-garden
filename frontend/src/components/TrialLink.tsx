import { useEffect, useRef, useState } from "react";
import { useSaved } from "../resume";
import type { Trial } from "../types";

/** 결론 아래의 "작게 시험해 보기". 틀리면 크게 잃을 결론에만 AI가 까닭 한 줄을 붙여 권하고, 나머지는 링크만 조용히 둔다. */
export default function TrialLink({
  id,
  conclusion,
  auto,
  busy = false,
  load,
  onPick,
  onStart,
}: {
  id: string;
  conclusion: string;
  /** 누르지 않아도 AI에 물어봐도 되나 */
  auto: boolean;
  busy?: boolean;
  load: (asked: boolean) => Promise<Trial>;
  /** 해 볼 일 하나를 골랐다 */
  onPick?: (text: string) => Promise<unknown>;
  /** 있으면 목록을 펼치지 않고 바로 넘어간다 */
  onStart?: () => void;
}) {
  const [kept, setKept] = useSaved<(Trial & { of: string }) | null>(`trial-${id}`, null); // 같은 결론은 한 번만 묻는다
  const got = kept?.of === conclusion ? kept : null;
  const [open, setOpen] = useState(false);
  const [asking, setAsking] = useState(false);
  const [text, setText] = useState("");
  const asked = useRef("");

  async function ask(byHand: boolean) {
    setAsking(true);
    try {
      const t = await load(byHand);
      if (t.tries.length) setKept({ ...t, of: conclusion });
    } catch {
      /* 도움말이 없어도 직접 적을 수 있다 */
    } finally {
      setAsking(false);
    }
  }
  useEffect(() => {
    if (!auto || got || asked.current === conclusion) return;
    asked.current = conclusion;
    ask(false);
  }, [conclusion, auto]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="trial" aria-live="polite">
      {got?.why && (
        <p className="trial-why small">
          <b>먼저 확인해 보면 좋아요</b>
          <br />
          {got.why}
        </p>
      )}
      <button
        className="link small"
        aria-expanded={onStart ? undefined : open}
        disabled={busy}
        onClick={() => {
          if (onStart) return onStart();
          setOpen(!open);
          if (!open && !got && !asking) ask(true);
        }}
      >
        작게 시험해 보기
      </button>
      {open && (
        <>
          {asking && (
            <p className="small muted" role="status">
              해 볼 만한 것을 찾는 중이에요…
            </p>
          )}
          <div className="meet-options">
            {got?.tries.map((t) => (
              <button key={t} className="choice" disabled={busy} onClick={() => onPick?.(t)}>
                <span>{t}</span>
              </button>
            ))}
          </div>
          <form
            className="meet-form"
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim()) onPick?.(text.trim());
            }}
          >
            <textarea rows={2} maxLength={500} value={text} aria-label="작게 해 볼 일" placeholder="작게 해 볼 일 직접 적기" onChange={(e) => setText(e.target.value)} />
            <button className="ghost" disabled={busy || !text.trim()}>
              할 일에 넣기
            </button>
          </form>
        </>
      )}
    </div>
  );
}
