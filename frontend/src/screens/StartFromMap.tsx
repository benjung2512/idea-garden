import { useMemo, useState } from "react";
import { api, ApiError } from "../api";
import type { Idea, MapNode, Mindmap } from "../types";
import { Choice, Focus } from "../components/Focus";
import MapPicker from "../components/MapPicker";
import { CARRY_MAX, below, kidsOf } from "../mapfold";
import { saveNow } from "../resume";

/** 마인드맵에서 이어 가기: 다룰 생각을 열 개 안팎으로 고르고, 문제 찾기부터 할지 바로 해결책을 만들지 사용자가 고른다. */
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
  const mine = branches.filter((b) => b.source !== "ai"); // AI가 한 말은 직접 고른 것만 가져간다
  const many = mine.length > CARRY_MAX;
  const [keep, setKeep] = useState<number[]>(many ? [] : mine.map((b) => b.id)); // 몇 개 안 되면 묻지 않고 모두
  const [step, setStep] = useState<"pick" | "where" | "problem">(many ? "pick" : "where");
  const [hmw, setHmw] = useState("");
  const [who, setWho] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function go(to: "discover" | "develop") {
    setBusy(true);
    setError("");
    try {
      const r = await api.startFromMap(map.id, { node_id: topic.id, keep_ids: keep, to, ...(to === "develop" ? { hmw_text: hmw.trim(), who: who.trim() || undefined } : {}) });
      // 키우기 화면이 고른 단계에서 열리도록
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
      <MapPicker
        nodes={map.nodes}
        topic={topic}
        kicker={topic.text}
        selected={keep}
        startWith={many && !keep.length ? "parts" : "each"}
        button={(ids) => (ids.length ? `생각 ${ids.length}개 가져가기` : "주제만 가져가기")}
        links={back(onClose, closeLabel)}
        onDone={(ids) => {
          setKeep(ids);
          setStep("where");
        }}
      />
    );

  if (step === "where")
    return (
      <Focus
        kicker={topic.text}
        title="어디서부터 이어 갈까요?"
        sub={branches.length ? `${topic.parent_id === null ? "마인드맵" : "이 가지"}에서 생각 ${keep.length}개를 카드로 가져가요.` : undefined}
        links={
          <>
            {branches.length > 0 && back(() => setStep("pick"), "가져갈 생각 고치기")}
            {back(onClose, closeLabel)}
          </>
        }
      >
        <Choice hint="질문에 답하며 문제를 더 넓게 보고, 풀 문제 하나를 정해요" onClick={() => !busy && go("discover")}>
          무엇이 문제인지부터 살펴볼래요
        </Choice>
        <Choice hint="풀 문제를 이미 안다면, 한 문장만 적고 바로 해결책을 떠올려요" onClick={() => setStep("problem")}>
          문제는 알겠어요, 해결책을 만들래요
        </Choice>
        {err}
      </Focus>
    );

  return (
    <Focus
      kicker={topic.text}
      title="어떤 문제를 풀고 싶나요?"
      sub="해결책을 떠올릴 때 계속 보일 한 문장이에요. 문제 찾기는 나중에 언제든 돌아가서 할 수 있어요."
      links={back(() => setStep("where"), "뒤로")}
    >
      <button type="button" className="example" onClick={() => setHmw(`어떻게 하면 "${topic.text}" 문제를 덜 수 있을까?`)}>
        <span className="muted small">예시</span> 어떻게 하면 "{topic.text}" 문제를 덜 수 있을까?
      </button>
      <textarea rows={3} autoFocus value={hmw} maxLength={500} aria-label="풀고 싶은 문제" placeholder="어떻게 하면 …할 수 있을까?" onChange={(e) => setHmw(e.target.value)} />
      <input value={who} maxLength={200} aria-label="누구의 문제인지" placeholder="누구의 문제인가요? (비워도 돼요)" onChange={(e) => setWho(e.target.value)} />
      {err}
      <button className="primary wide" disabled={busy || !hmw.trim()} onClick={() => go("develop")}>
        해결책 만들러 가기
      </button>
    </Focus>
  );
}
