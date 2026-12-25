import { useMemo, useState } from "react";
import { api, ApiError } from "../api";
import type { Idea, MapNode, Mindmap } from "../types";
import { Choice, Focus } from "../components/Focus";
import { below, kidsOf } from "../mapfold";
import { saveNow } from "../resume";

/** 더블 다이아몬드로 넘어가기: 첫 번째 다이아부터 할지 바로 두 번째로 갈지 사용자가 고른다. 가져갈 가지는 원하면 고친다. */
export default function StartFromMap({
  map,
  topic,
  closeLabel,
  onClose,
  onStart,
}: {
  map: Mindmap;
  topic: MapNode;
  closeLabel: string;
  onClose: () => void;
  onStart: (idea: Idea) => void;
}) {
  const branches = useMemo(() => below(kidsOf(map.nodes), topic.id), [map, topic.id]);
  // 내가 쓴 생각은 미리 골라 두고, AI가 한 말은 직접 고른 것만 가져간다
  const [keep, setKeep] = useState<Set<number>>(() => new Set(branches.filter((b) => b.source !== "ai").slice(0, 100).map((b) => b.id)));
  const [step, setStep] = useState<"where" | "pick" | "problem">("where");
  const [hmw, setHmw] = useState("");
  const [who, setWho] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function go(to: "discover" | "develop") {
    setBusy(true);
    setError("");
    try {
      const r = await api.startFromMap(map.id, { node_id: topic.id, keep_ids: [...keep], to, ...(to === "develop" ? { hmw_text: hmw.trim(), who: who.trim() || undefined } : {}) });
      // 키우기 화면이 고른 다이아에서 열리도록
      saveNow(`idea-${r.idea.id}-stage`, to === "develop" ? "grow" : "discover");
      if (r.definition_id) saveNow(`idea-${r.idea.id}-def`, r.definition_id);
      onStart(r.idea);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "시작하지 못했어요. 잠시 뒤 다시 해 주세요.");
      setBusy(false);
    }
  }

  const back = (to: () => void, label: string) => (
    <button className="link small" onClick={to}>
      {label}
    </button>
  );
  const err = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );

  if (step === "pick")
    return (
      <Focus
        kicker={topic.text}
        title="어떤 생각을 가져갈까요?"
        sub="고른 가지는 카드가 되어 따라가요. 나머지는 마인드맵에 그대로 있어요."
        links={
          <>
            {back(() => setKeep(new Set(branches.slice(0, 100).map((b) => b.id))), "모두 고르기")}
            {back(() => setKeep(new Set()), "모두 빼기")}
          </>
        }
      >
        <div className="mm-picks">
          {branches.map((b) => (
            <label key={b.id} className="check">
              <input
                type="checkbox"
                checked={keep.has(b.id)}
                onChange={() =>
                  setKeep((k) => {
                    const n = new Set(k);
                    if (!n.delete(b.id)) n.add(b.id);
                    return n;
                  })
                }
              />
              <span>
                {b.text} {b.source === "ai" && <span className="badge">AI가 한 말</span>}
              </span>
            </label>
          ))}
        </div>
        <button className="primary wide" disabled={keep.size > 100} onClick={() => setStep("where")}>
          {keep.size > 100 ? "100개까지 가져갈 수 있어요" : keep.size ? `${keep.size}개로 정하기` : "주제만 가져가기"}
        </button>
      </Focus>
    );

  if (step === "where")
    return (
      <Focus
        kicker={topic.text}
        title="어디서부터 이어 갈까요?"
        sub={branches.length ? `${topic.parent_id === null ? "마인드맵" : "이 가지"}에서 생각 ${keep.size}개를 카드로 가져가요.` : undefined}
        links={
          <>
            {branches.length > 0 && back(() => setStep("pick"), "가져갈 생각 고르기")}
            {back(onClose, closeLabel)}
          </>
        }
      >
        <Choice hint="문제를 더 넓게 보고, 묶어서 정의해요" onClick={() => !busy && go("discover")}>
          첫 번째 다이아: 문제를 더 살펴보기
        </Choice>
        <Choice hint="발견과 정의를 건너뛰고, 풀 문제 한 문장만 적으면 돼요" onClick={() => setStep("problem")}>
          두 번째 다이아: 바로 해결책 떠올리기
        </Choice>
        {err}
      </Focus>
    );

  return (
    <Focus
      kicker={topic.text}
      title="어떤 문제를 풀고 싶나요?"
      sub="해결책을 떠올릴 때 계속 보일 한 문장이에요. 발견과 정의는 나중에 언제든 돌아가서 할 수 있어요."
      links={back(() => setStep("where"), "뒤로")}
    >
      <button type="button" className="example" onClick={() => setHmw(`어떻게 하면 "${topic.text}" 문제를 덜 수 있을까?`)}>
        <span className="muted small">예시</span> 어떻게 하면 "{topic.text}" 문제를 덜 수 있을까?
      </button>
      <textarea rows={3} autoFocus value={hmw} maxLength={500} aria-label="풀고 싶은 문제" placeholder="어떻게 하면 …할 수 있을까?" onChange={(e) => setHmw(e.target.value)} />
      <input value={who} maxLength={200} aria-label="누구의 문제인지" placeholder="누구의 문제인가요? (비워도 돼요)" onChange={(e) => setWho(e.target.value)} />
      {err}
      <button className="primary wide" disabled={busy || !hmw.trim()} onClick={() => go("develop")}>
        해결책 떠올리러 가기
      </button>
    </Focus>
  );
}
