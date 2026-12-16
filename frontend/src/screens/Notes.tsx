import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { Idea } from "../types";

/** 메인: 앱을 열면 바로 빈 입력창. 불편함·아이디어를 자유롭게 쌓아 두고, 키우고 싶은 하나를 고른다. */
export default function Notes({ onGrow }: { onGrow: (idea: Idea) => void }) {
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [starting, setStarting] = useState<number | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    api.ideas().then(setIdeas);
    inputRef.current?.focus();
  }, []);

  async function save() {
    const text = draft.trim();
    if (!text) return;
    setSaving(true);
    try {
      const idea = await api.createIdea(text);
      setIdeas((xs) => [idea, ...xs]);
      setDraft("");
      inputRef.current?.focus();
    } finally {
      setSaving(false);
    }
  }

  async function grow(idea: Idea) {
    setStarting(idea.id);
    try {
      onGrow(idea.growing_since ? idea : await api.grow(idea.id));
    } finally {
      setStarting(null);
    }
  }

  return (
    <section>
      <div className="composer">
        <textarea
          ref={inputRef}
          rows={3}
          value={draft}
          placeholder="오늘 불편했던 것, 떠오른 생각을 그냥 적어 보세요"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              save();
            }
          }}
        />
        <button className="primary" disabled={saving || !draft.trim()} onClick={save}>
          심기
        </button>
      </div>
      <p className="muted small">Enter로 바로 심어요. 여러 개 쌓아 두고, 키우고 싶은 걸 골라 더블 다이아몬드로 발전시켜요.</p>

      {ideas.length === 0 && <p className="empty">아직 심은 씨앗이 없어요.</p>}
      <ul className="cards">
        {ideas.map((i) => (
          <li key={i.id} className={`card note${i.growing_since ? " growing" : ""}`}>
            <p>{i.raw_text}</p>
            <div className="note-foot">
              {i.growing_since ? (
                <span className="badge">키우는 중</span>
              ) : (
                <button
                  className="link small"
                  onClick={async () => {
                    await api.deleteIdea(i.id);
                    setIdeas((xs) => xs.filter((x) => x.id !== i.id));
                  }}
                >
                  지우기
                </button>
              )}
              <button className="ghost" disabled={starting === i.id} onClick={() => grow(i)}>
                {i.growing_since ? "이어서 키우기" : "이걸 키우기"}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
