import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { Card, Stage } from "../types";
import { STAGE_KO } from "../types";

/**
 * 맨 위에서 언제든 떠오른 생각을 적는다. 하던 화면은 그대로 둔다.
 * - 키우는 중: 이 주제의 "생각 메모". 질문의 답이 아니어도 되고, 정의에서 다른 카드와 함께 묶을 수 있다.
 *   주제와 다른 아이디어면 "새 아이디어로 따로 심기"로 메인 기록에 출처와 함께 남긴다.
 * - 그 밖: 메인 기록에 새 아이디어로.
 */
export default function SparkButton({ ideaId, stage, onMemo }: { ideaId?: number; stage?: Stage; onMemo?: () => void }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [memos, setMemos] = useState<Card[]>([]);
  const [editing, setEditing] = useState<number | null>(null); // 고치는 중인 메모
  const [removing, setRemoving] = useState<number | null>(null); // 지울지 한 번 더 묻는 메모
  const inTopic = ideaId !== undefined && stage !== undefined;

  useEffect(() => {
    if (!open || ideaId === undefined) return;
    api.cards(ideaId).then(
      (cs) => setMemos(cs.filter((c) => c.source === "memo")),
      () => setError("지난 메모를 불러오지 못했어요"),
    );
  }, [open, ideaId]);

  /** 저장에 실패하면 쓰던 글은 그대로 두고 이유만 보여 준다 */
  async function run(work: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setNote("");
    try {
      await work();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했어요. 다시 눌러 주세요");
    } finally {
      setBusy(false);
    }
  }

  const saveIdea = () =>
    run(async () => {
      if (!text.trim()) return;
      await api.createIdea(text.trim(), inTopic ? { origin_idea_id: ideaId, origin_stage: stage } : undefined);
      setText("");
      setNote("🌱 기록하기 탭에 새 아이디어로 심었어요.");
    });

  const saveMemo = () =>
    run(async () => {
      if (!text.trim() || !inTopic) return;
      if (editing !== null) {
        const c = await api.editCard(editing, text.trim());
        setMemos((ms) => ms.map((m) => (m.id === c.id ? c : m)));
        setEditing(null);
        setNote("메모를 고쳤어요.");
      } else {
        const c = await api.addMemo(ideaId, text.trim(), stage);
        setMemos((ms) => [c, ...ms]);
        setNote("이 아이디어에 메모했어요.");
      }
      setText("");
      onMemo?.();
    });

  const remove = (id: number) =>
    run(async () => {
      await api.deleteCard(id);
      setMemos((ms) => ms.filter((m) => m.id !== id));
      setRemoving(null);
      if (editing === id) {
        setEditing(null);
        setText("");
      }
      onMemo?.();
    });

  const save = inTopic ? saveMemo : saveIdea;
  const close = () => {
    setOpen(false);
    setNote("");
    setError("");
    setRemoving(null);
  };

  if (!open)
    return (
      <button className="link small spark-link" onClick={() => setOpen(true)}>
        {inTopic ? "✎ 생각 메모" : "✨ 떠오른 아이디어 적기"}
      </button>
    );

  return (
    <div className="spark-sheet" role="dialog" aria-label={inTopic ? "생각 메모" : "방금 떠오른 아이디어"}>
      <p className="small muted" role="status">
        {note || (inTopic ? "질문의 답이 아니어도 괜찮아요. 떠오른 대로 적어 두세요." : "방금 떠오른 것, 한 줄이면 충분해요.")}
      </p>
      <textarea
        rows={inTopic ? 3 : 2}
        autoFocus
        maxLength={2000}
        value={text}
        placeholder={inTopic ? "이 아이디어에 대해 떠오른 생각" : "방금 떠오른 아이디어"}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            save();
          }
        }}
      />
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button className="primary" disabled={busy || !text.trim()} onClick={save}>
          {!inTopic ? "심어 두기" : editing !== null ? "고치기" : "메모하기"}
        </button>
        {inTopic && editing === null && text.trim() && (
          <button className="link small" disabled={busy} onClick={saveIdea}>
            새 아이디어로 따로 심기
          </button>
        )}
        {editing !== null && (
          <button className="link small" onClick={() => (setEditing(null), setText(""))}>
            고치기 취소
          </button>
        )}
        <button className="link small" onClick={close}>
          닫기
        </button>
      </div>
      {inTopic && memos.length > 0 && (
        <ul className="memo-list" aria-label="이 아이디어의 메모">
          {memos.map((m) => (
            <li key={m.id}>
              {m.text}
              <span className="muted"> · {STAGE_KO[m.stage ?? "discover"]}</span>
              <div className="memo-actions">
                <button className="link small" onClick={() => (setEditing(m.id), setText(m.text), setNote(""))}>
                  고치기
                </button>
                <button className="link small" disabled={busy} onClick={() => (removing === m.id ? remove(m.id) : setRemoving(m.id))}>
                  {removing === m.id ? "정말 지우기" : "지우기"}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
