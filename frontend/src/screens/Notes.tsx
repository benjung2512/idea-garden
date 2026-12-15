import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { DueTest, Idea, Mission, Stage } from "../types";
import { STAGE_KO } from "../types";

/** 메인: 앱을 열면 바로 빈 입력창. 불편함·아이디어를 자유롭게 쌓아 두고, 키우고 싶은 하나를 고른다. */
export default function Notes({ onGrow }: { onGrow: (idea: Idea) => void }) {
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [starting, setStarting] = useState<number | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const [due, setDue] = useState<DueTest[]>([]);
  const [missions, setMissions] = useState<{ mission: Mission; idea_text: string }[]>([]);

  useEffect(() => {
    api.ideas().then(setIdeas);
    api.dueTests().then(setDue);
    api.openMissions().then(setMissions);
    inputRef.current?.focus();
  }, []);

  /** 해 볼 일에서 그 주제 열기 */
  async function openIdea(id: number) {
    onGrow(ideas.find((i) => i.id === id) ?? (await api.idea(id)));
  }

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

      {(due.length > 0 || missions.length > 0) && (
        <div className="todo">
          <h3>해 볼 일</h3>
          {due.map((d) => (
            <div key={`t${d.test.id}`} className="todo-item">
              <p className="small">
                🧪 <b>테스트 해 보셨어요?</b> {d.test.action}
              </p>
              <p className="small muted">
                {d.idea_text} · {d.solution_text}
              </p>
              {d.idea_id && (
                <button className="ghost" onClick={() => openIdea(d.idea_id!)}>
                  결과 적으러 가기
                </button>
              )}
            </div>
          ))}
          {missions.map(({ mission: m, idea_text }) => (
            <div key={`m${m.id}`} className="todo-item">
              <p className="small">
                {{ ask: "🗣️", search: "🔎", observe: "👀" }[m.kind]} {m.text}
              </p>
              <p className="small muted">{idea_text}</p>
              <button className="ghost" onClick={() => openIdea(m.idea_id)}>
                했어요, 결과 적기
              </button>
            </div>
          ))}
        </div>
      )}

      {ideas.length === 0 && <p className="empty">아직 심은 씨앗이 없어요.</p>}
      <ul className="cards">
        {ideas.map((i) => (
          <li key={i.id} className={`card note${i.growing_since ? " growing" : ""}`}>
            <p>{i.raw_text}</p>
            {i.origin_text && (
              <p className="small muted origin">
                ✨ "{i.origin_text}" {STAGE_KO[i.origin_stage as Stage] ?? ""} 중에 떠오름
              </p>
            )}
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
