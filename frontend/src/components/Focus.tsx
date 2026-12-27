import { useState, type ReactNode } from "react";
import type { StuckTool } from "./StuckHelp";

/**
 * 한 화면에 생각 하나: 작은 머리말, 질문(또는 미션) 하나, 입력 하나, 버튼 하나.
 * 목록·도구·다른 길은 아래 작은 링크로만 둔다.
 */
export function Focus({
  kicker,
  title,
  sub,
  note,
  children,
  links,
  hint,
}: {
  /** "막혔어요"에서 본 힌트: 답하는 동안 질문 아래에 계속 보여 준다 */
  hint?: { title: string; body: string; onClose: () => void } | null;
  kicker?: ReactNode;
  title: ReactNode;
  sub?: ReactNode;
  note?: ReactNode;
  children?: ReactNode;
  links?: ReactNode;
}) {
  return (
    <div className="focus">
      {note && <p className="focus-note">{note}</p>}
      {kicker && <p className="focus-kicker">{kicker}</p>}
      <h2 className="focus-title">{title}</h2>
      {sub && <p className="focus-sub">{sub}</p>}
      {hint && (
        <div className="focus-hint">
          <span>
            💡 <b>{hint.title}</b> {hint.body}
          </span>
          <button className="x" aria-label="힌트 닫기" onClick={hint.onClose}>
            ×
          </button>
        </div>
      )}
      {children && <div className="focus-body">{children}</div>}
      {links && <div className="focus-links">{links}</div>}
    </div>
  );
}

/** 고르기 한 줄 (선택지형 화면) */
export function Choice({ children, hint, onClick, on }: { children: ReactNode; hint?: ReactNode; onClick: () => void; on?: boolean }) {
  return (
    <button className={`choice${on ? " on" : ""}`} onClick={onClick}>
      <span>{children}</span>
      {hint && <span className="choice-hint">{hint}</span>}
    </button>
  );
}

/** 글 한 칸 + 버튼 하나. Enter로 넘어간다 (Shift+Enter는 줄바꿈). */
export function Answer({
  placeholder,
  button,
  onSubmit,
  initial = "",
  onText,
  allowEmpty = false,
  examples,
}: {
  placeholder?: string;
  button: string;
  onSubmit: (text: string) => Promise<void> | void;
  initial?: string;
  /** 쓰는 동안의 글 (쓰다 만 글을 다른 화면으로 가져갈 때). 넘기고 나면 빈 글을 준다 */
  onText?: (text: string) => void;
  allowEmpty?: boolean;
  /** 누르면 바로 입력칸에 채워지는 예시 (고쳐 쓰면 된다) */
  examples?: string[];
}) {
  const [text, setLocal] = useState(initial);
  const setText = (t: string) => {
    setLocal(t);
    onText?.(t);
  };
  const [busy, setBusy] = useState(false);
  async function go() {
    if (!allowEmpty && !text.trim()) return;
    setBusy(true);
    try {
      await onSubmit(text.trim());
      setText("");
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {examples && examples.length > 0 && (
        <div className="examples">
          {examples.map((x) => (
            <button key={x} type="button" className="example" onClick={() => setText(x)}>
              <span className="muted small">예시</span> {x}
            </button>
          ))}
        </div>
      )}
      <textarea
        rows={3}
        autoFocus
        value={text}
        placeholder={placeholder ?? "떠오르는 대로 적어 보세요"}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            go();
          }
        }}
      />
      <button className="primary wide" disabled={busy || (!allowEmpty && !text.trim())} onClick={go}>
        {button}
      </button>
    </>
  );
}

/** "막혔어요" 화면: 도구를 한 줄씩 고르고, 고른 도구 하나만 보여 준다. */
export function StuckScreen({
  tools,
  onClose,
  kicker,
}: {
  tools: StuckTool[];
  /** 안내형 도구를 보고 돌아가면 그 도구를 넘겨 준다 (질문 화면에 힌트로 띄울 수 있게) */
  onClose: (seen?: StuckTool) => void;
  kicker?: ReactNode;
}) {
  const [picked, setPicked] = useState<StuckTool | null>(null);
  if (picked?.body)
    return (
      <Focus kicker={kicker} title={picked.label.split("→").pop()!.trim()} sub={picked.body}>
        <button className="primary wide" onClick={() => onClose(picked)}>
          질문으로 돌아가기
        </button>
        <button className="link small" onClick={() => setPicked(null)}>
          다른 도구 보기
        </button>
      </Focus>
    );
  return (
    <Focus
      kicker={kicker}
      title="어디서 막혔나요?"
      links={
        <button className="link small" onClick={() => onClose()}>
          돌아가기
        </button>
      }
    >
      {tools.map((t) => (
        <Choice
          key={t.key}
          onClick={() => {
            if (t.onPick) t.onPick();
            else setPicked(t);
          }}
        >
          {t.label}
        </Choice>
      ))}
    </Focus>
  );
}

export function Loading({ text = "신선이 생각하는 중…" }: { text?: string }) {
  return (
    <div className="focus">
      <p className="muted">{text}</p>
    </div>
  );
}
