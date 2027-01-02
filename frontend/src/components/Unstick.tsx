import { useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../api";
import type { Question } from "../types";
import { Answer, Focus, Loading } from "./Focus";
import { looksStuck } from "./StuckHelp";

/** "막혔어요": 도구를 고르게 하지 않고, 막힌 질문을 이 안건에 맞춘 더 쉬운 질문으로 바로 바꿔 준다. */
export default function Unstick({
  kicker,
  stuck,
  fixed,
  load,
  initial,
  button,
  onAnswer,
  links,
}: {
  kicker: ReactNode;
  /** 막힌 질문 */
  stuck: string;
  /** 서버에 닿지 못했을 때 쓸 질문 */
  fixed: string[];
  load: () => Promise<Question>;
  initial?: string;
  button: string;
  /** q가 없으면 정해 둔 질문에 답한 것이다 */
  onAnswer: (text: string, q?: Question) => Promise<void> | void;
  links: ReactNode;
}) {
  const [now, setNow] = useState<{ text: string; q?: Question } | null>(null);
  const turn = useRef(0);
  const text = useRef(initial ?? ""); // 질문을 바꿔도 쓰던 글은 남긴다

  async function next() {
    const last = now?.q;
    setNow(null);
    if (last) api.feedback(last.id, "skip").catch(() => {});
    try {
      const q = await load();
      setNow({ text: q.question_text, q });
    } catch {
      setNow({ text: fixed[turn.current++ % fixed.length] });
    }
  }
  const asked = useRef(false); // 개발 모드에서 효과가 두 번 돌아도 한 번만 묻는다
  useEffect(() => {
    if (asked.current) return;
    asked.current = true;
    next();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!now) return <Loading text="더 쉬운 질문으로 바꾸는 중…" />;
  return (
    <Focus kicker={kicker} title={now.text} sub={`막힌 질문: ${stuck}`} links={links}>
      <Answer
        key={now.text}
        initial={text.current}
        onText={(t) => (text.current = t)}
        button={button}
        onSubmit={(t) => {
          if (!looksStuck(t)) return onAnswer(t, now.q);
          text.current = "";
          return next();
        }}
      />
      <button className="ghost wide" onClick={next}>
        다른 질문으로
      </button>
    </Focus>
  );
}
