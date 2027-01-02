import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { DueTest, Idea, Mindmap, Mission, Stage } from "../types";
import { STAGE_KO } from "../types";
import { Focus } from "../components/Focus";
import StartFromMap from "./StartFromMap";

/** 메인: 앱을 열면 바로 빈 입력창. 불편함·아이디어를 자유롭게 쌓아 두고, 키우고 싶은 하나를 고른다. */
export default function Notes({ onGrow, onMap }: { onGrow: (idea: Idea) => void; onMap: (mapId: number) => void }) {
  const [ideas, setIdeas] = useState<Idea[]>([]);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [starting, setStarting] = useState<number | null>(null);
  const [mapStart, setMapStart] = useState<Mindmap | null>(null); // 마인드맵이 있는 기록을 키울 때: 어느 다이아부터 갈지 고르는 중
  const inputRef = useRef<HTMLTextAreaElement>(null);

  const [due, setDue] = useState<DueTest[]>([]);
  const [missions, setMissions] = useState<{ mission: Mission; idea_text: string }[]>([]);
  const [todoAt, setTodoAt] = useState<number | null>(null); // 해 볼 일을 한 장씩 볼 때 위치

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
      if (!idea.growing_since && idea.map_id) return setMapStart(await api.mindmap(idea.map_id));
      onGrow(idea.growing_since ? idea : await api.grow(idea.id));
    } finally {
      setStarting(null);
    }
  }

  /** 더블 다이아몬드에 들어가기 전에, 이 기록을 가운데 두고 마인드맵으로 먼저 펼치기 */
  async function openMap(idea: Idea) {
    setStarting(idea.id);
    try {
      onMap((await api.createMindmap({ idea_id: idea.id })).id);
    } finally {
      setStarting(null);
    }
  }

  if (mapStart)
    return (
      <section>
        <StartFromMap
          map={mapStart}
          topic={mapStart.nodes.find((n) => n.parent_id === null)!}
          closeLabel="기록하기로"
          onClose={() => setMapStart(null)}
          onStart={onGrow}
        />
      </section>
    );

  // 해 볼 일: 한 장씩
  const todos = [
    ...due.map((d) => ({
      key: `t${d.test.id}`,
      kicker: `테스트 결과 · ${d.idea_text ?? ""}`,
      title: d.test.action,
      sub: `아이디어: ${d.solution_text}`,
      button: "결과 적으러 가기",
      ideaId: d.idea_id,
    })),
    ...missions.map(({ mission: m, idea_text }) => ({
      key: `m${m.id}`,
      kicker: `${m.kind === "try" ? "먼저 해 볼 일" : "현장 미션"} · ${idea_text}`,
      title: m.text,
      sub: undefined as string | undefined,
      button: "했어요, 결과 적기",
      ideaId: m.idea_id as number | null,
    })),
  ];
  if (todoAt !== null && todos[todoAt]) {
    const t = todos[todoAt];
    return (
      <section>
        <Focus
          kicker={`${todoAt + 1}/${todos.length} · ${t.kicker}`}
          title={t.title}
          sub={t.sub}
          links={
            <>
              {todoAt < todos.length - 1 && (
                <button className="link small" onClick={() => setTodoAt(todoAt + 1)}>
                  다음 일
                </button>
              )}
              <button className="link small" onClick={() => setTodoAt(null)}>
                기록하기로
              </button>
            </>
          }
        >
          {t.ideaId && (
            <button className="primary wide" onClick={() => openIdea(t.ideaId!)}>
              {t.button}
            </button>
          )}
        </Focus>
      </section>
    );
  }

  return (
    <section>
      <div className="composer">
        <textarea
          ref={inputRef}
          rows={3}
          value={draft}
          placeholder="오늘의 아이디어, 떠오른 생각을 그냥 적어 보세요"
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
      <p className="muted small">Enter로 바로 심어요. 여러 개 쌓아 두고, 하나를 골라 마인드맵으로 넓게 펼쳐 봐요.</p>

      {due.length + missions.length > 0 && (
        <button className="todo-line" onClick={() => setTodoAt(0)}>
          🧪 해 볼 일 {due.length + missions.length}개 <span aria-hidden>→</span>
        </button>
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
            {i.map_id && (
              <button className="note-map" disabled={starting === i.id} onClick={() => onMap(i.map_id!)}>
                <span>마인드맵{i.map_branches ? ` · 가지 ${i.map_branches}개` : ""}</span>
                <span aria-hidden>→</span>
              </button>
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
                  {i.map_id ? "기록에서 빼기" : "지우기"}
                </button>
              )}
              {i.growing_since ? (
                <button className="ghost" disabled={starting === i.id} onClick={() => grow(i)}>
                  이어서 키우기
                </button>
              ) : i.map_id ? (
                <button className="ghost" disabled={starting === i.id} onClick={() => grow(i)}>
                  키우기
                </button>
              ) : (
                <span className="note-go">
                  <button className="link small" disabled={starting === i.id} onClick={() => grow(i)}>
                    바로 키우기
                  </button>
                  <button className="ghost" disabled={starting === i.id} onClick={() => openMap(i)}>
                    마인드맵으로 펼치기
                  </button>
                </span>
              )}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
