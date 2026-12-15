import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { Idea, Mission, MissionKind } from "../types";
import { MISSION_KINDS, missionTemplate } from "../stuck";

export interface MissionSeed {
  question?: string;
  question_log_id?: number;
  n: number; // 같은 질문에서 다시 눌러도 열리게
}

const KIND_EMOJI = Object.fromEntries(MISSION_KINDS.map((k) => [k.key, k.emoji])) as Record<MissionKind, string>;

/**
 * 현장 미션: 동료에게 묻기·검색해 보기·직접 지켜보기처럼 앱 밖에서 해야 하는 일.
 * 문장은 고정 틀을 사용자가 고쳐 쓰고(AI 없음), 해 보고 적은 결과는 그대로 발견 카드가 된다.
 */
export default function Missions({
  idea,
  seed,
  onCard,
}: {
  idea: Idea;
  seed: MissionSeed | null;
  onCard: () => void;
}) {
  const [missions, setMissions] = useState<Mission[]>([]);
  const [kind, setKind] = useState<MissionKind | null>(null);
  const [text, setText] = useState("");
  const [from, setFrom] = useState<MissionSeed | null>(null);

  useEffect(() => {
    api.missions(idea.id).then(setMissions);
  }, [idea.id]);

  useEffect(() => {
    if (!seed) return;
    setFrom(seed);
    setKind("ask");
    setText(missionTemplate("ask", idea.raw_text, seed.question));
  }, [seed, idea.raw_text]);

  function pick(k: MissionKind) {
    setKind(k);
    setText(missionTemplate(k, idea.raw_text, from?.question));
  }

  async function add() {
    if (!kind || !text.trim()) return;
    const m = await api.addMission(idea.id, { kind, text: text.trim(), question_log_id: from?.question_log_id });
    setMissions((ms) => [...ms, m]);
    setKind(null);
    setText("");
    setFrom(null);
  }

  const replace = (m: Mission) => setMissions((ms) => ms.map((x) => (x.id === m.id ? m : x)));
  const todo = missions.filter((m) => m.status === "todo");
  const done = missions.filter((m) => m.status === "done");

  return (
    <div className="missions">
      <h3>현장 미션</h3>
      <p className="muted small">
        발견은 짐작을 확인하는 단계예요. 앱 밖에서 직접 묻고, 찾아보고, 지켜본 것이 가장 좋은 재료가 돼요. 해 보고 알게 된 것은 그대로 카드로 심어요.
      </p>

      {todo.map((m) => (
        <MissionItem key={m.id} m={m} onChange={replace} onDone={onCard} />
      ))}

      <div className="mission-new">
        <div className="pick">
          {MISSION_KINDS.map((k) => (
            <button key={k.key} className={`pill${kind === k.key ? " on" : ""}`} onClick={() => pick(k.key)}>
              {k.emoji} {k.label}
            </button>
          ))}
        </div>
        {kind && (
          <>
            {from?.question && <p className="small muted">이 질문에서: {from.question}</p>}
            <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} />
            <p className="small muted">누구에게, 어디서, 무엇을 할지 내 상황에 맞게 고쳐 써도 돼요.</p>
            <div className="row">
              <button className="primary" disabled={!text.trim()} onClick={add}>
                미션으로 남기기
              </button>
              <button className="link small" onClick={() => setKind(null)}>
                취소
              </button>
            </div>
          </>
        )}
      </div>

      {done.length > 0 && (
        <details className="versions">
          <summary className="muted small">해 본 미션 {done.length}개 (결과는 카드로 심었어요)</summary>
          {done.map((m) => (
            <p key={m.id} className="small">
              {KIND_EMOJI[m.kind as MissionKind]} {m.text} → <b>{m.result}</b>
            </p>
          ))}
        </details>
      )}
    </div>
  );
}

function MissionItem({ m, onChange, onDone }: { m: Mission; onChange: (m: Mission) => void; onDone: () => void }) {
  const [result, setResult] = useState("");
  const [error, setError] = useState("");
  async function done() {
    setError("");
    try {
      onChange(await api.editMission(m.id, { result: result.trim(), status: "done" }));
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했어요");
    }
  }
  return (
    <div className="mission card">
      <p>
        {KIND_EMOJI[m.kind as MissionKind]} {m.text}
      </p>
      <textarea
        rows={2}
        placeholder="해 보고 알게 된 것 (들은 말, 본 장면 그대로)"
        value={result}
        onChange={(e) => setResult(e.target.value)}
      />
      {error && <p className="error">{error}</p>}
      <div className="row">
        <button className="primary" disabled={!result.trim()} onClick={done}>
          했어요 · 카드로 심기
        </button>
        <button className="link small" onClick={async () => onChange(await api.editMission(m.id, { status: "dropped" }))}>
          안 할래요
        </button>
      </div>
    </div>
  );
}
