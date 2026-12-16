import { useState } from "react";
import { api } from "../api";
import type { Stage } from "../types";
import { STAGE_KO } from "../types";

/**
 * 어느 단계에서든 "방금 떠오른 아이디어"를 흐름을 끊지 않고 한 줄로 적어 둔다.
 * 메인 기록으로 저장되고, 어느 주제의 어느 단계에서 떠올랐는지 함께 남는다.
 */
export default function SparkButton({ ideaId, stage }: { ideaId?: number; stage?: Stage }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  async function save() {
    if (!text.trim()) return;
    setBusy(true);
    try {
      await api.createIdea(text.trim(), ideaId && stage ? { origin_idea_id: ideaId, origin_stage: stage } : undefined);
      setText("");
      setSaved(true);
      setTimeout(() => {
        setSaved(false);
        setOpen(false);
      }, 1400);
    } finally {
      setBusy(false);
    }
  }

  if (!open)
    return (
      <button className="link small spark-link" onClick={() => setOpen(true)} aria-label="방금 떠오른 아이디어 적기">
        ✨ 떠오른 아이디어 적기
      </button>
    );

  return (
    <div className="spark-sheet" role="dialog" aria-label="방금 떠오른 아이디어">
      {saved ? (
        <p>🌱 기록하기 탭에 심었어요. 지금 하던 걸 이어서 하세요.</p>
      ) : (
        <>
          <p className="small muted">
            {stage ? `${STAGE_KO[stage]} 단계를 하다 떠오른 것, ` : "방금 떠오른 것, "}한 줄이면 충분해요. 나중에 따로 키울 수 있어요.
          </p>
          <textarea
            rows={2}
            autoFocus
            value={text}
            placeholder="방금 떠오른 아이디어"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                save();
              }
            }}
          />
          <div className="row">
            <button className="primary" disabled={busy || !text.trim()} onClick={save}>
              심어 두기
            </button>
            <button className="link small" onClick={() => setOpen(false)}>
              닫기
            </button>
          </div>
        </>
      )}
    </div>
  );
}
