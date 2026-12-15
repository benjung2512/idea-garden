import { useEffect, useState } from "react";

/** 막혔을 때 고를 수 있는 도구 하나. body는 고정 안내(AI 없음), onPick은 다른 화면·기능으로 이어 준다. */
export interface StuckTool {
  key: string;
  label: string;
  body?: string;
  onPick?: () => void;
}

/** 사용자가 "막혔어요"라고 하면 그 자리에 맞는 사고 도구를 고르게 한다. 강제로 띄우지 않고, 고르는 것도 사용자. */
export default function StuckHelp({
  tools,
  open: openProp = false,
  label = "막혔어요",
}: {
  tools: StuckTool[];
  open?: boolean;
  label?: string;
}) {
  const [open, setOpen] = useState(openProp);
  const [picked, setPicked] = useState<string | null>(null);
  useEffect(() => {
    if (openProp) setOpen(true);
  }, [openProp]);

  if (!tools.length) return null;
  const tool = tools.find((t) => t.key === picked);

  return (
    <div className="stuck">
      {!open ? (
        <button className="link small" onClick={() => setOpen(true)}>
          {label}
        </button>
      ) : (
        <>
          <p className="small muted">막히면 골라 써 보세요</p>
          <div className="stuck-tools">
            {tools.map((t) => (
              <button
                key={t.key}
                className={`pill${picked === t.key ? " on" : ""}`}
                onClick={() => {
                  setPicked(t.key);
                  t.onPick?.();
                }}
              >
                {t.label}
              </button>
            ))}
          </div>
          {tool?.body && <p className="stuck-body small">{tool.body}</p>}
          <button
            className="link small"
            onClick={() => {
              setOpen(false);
              setPicked(null);
            }}
          >
            접기
          </button>
        </>
      )}
    </div>
  );
}

/** 답 대신 "모르겠어요·막혀요" 같은 말을 쓰면 도구를 먼저 보여 준다 (나중엔 경량 모델이 판단). */
export const looksStuck = (t: string) => /^(음+\s*)?(잘\s*)?(모르겠|몰라|막혀|막혔|글쎄|생각이 안)/.test(t.trim());

/** 짐작이 섞인 답인지 (외부 확인 미션을 제안할지). 해석하지 않고 말투만 본다. */
export const looksGuess = (t: string) => /것 같|거 같|듯|아마|모르겠|추측|일걸|않을까|있을까/.test(t);
