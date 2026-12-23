import { useEffect, useState } from "react";
import { api } from "../api";
import type { Idea } from "../types";
import Discover from "./Discover";
import Define from "./Define";
import Grow, { GardenExtras } from "./Grow";
import SparkButton from "../components/SparkButton";
import { useSaved } from "../resume";

export type JourneyStage = "discover" | "define" | "grow";
type Stage = JourneyStage;
type FlowStage = import("../types").Stage;

const STAGES: { key: Stage; label: string }[] = [
  { key: "discover", label: "1. 발견" },
  { key: "define", label: "2. 정의" },
  { key: "grow", label: "3. 발전·전달" },
];

/** 키우기 탭: 키우는 중인 기록 목록 → 하나를 열면 더블 다이아몬드 단계 */
export default function Journeys({
  open,
  onOpen,
  onStage,
  memoRev,
}: {
  open: Idea | null;
  onOpen: (idea: Idea | null) => void;
  /** 지금 보고 있는 단계 (위쪽 "떠오른 아이디어 적기"가 출처로 남긴다) */
  onStage: (s: FlowStage | null) => void;
  /** 위쪽에서 생각 메모가 바뀐 횟수. 바뀌면 카드 목록을 다시 읽는다 */
  memoRev: number;
}) {
  const [ideas, setIdeas] = useState<Idea[]>([]);

  useEffect(() => {
    if (!open) api.ideas(true).then(setIdeas);
  }, [open]);

  if (open) return <Journey idea={open} onBack={() => onOpen(null)} onStage={onStage} memoRev={memoRev} />;

  return (
    <section>
      <h3>키우는 아이디어</h3>
      {ideas.length === 0 && <p className="empty">마인드맵에서 가지 하나를 골라 시작하거나, 기록하기 탭에서 “바로 키우기”를 눌러 주세요.</p>}
      {ideas.map((i) => (
        <button key={i.id} className="def-item journey-item" onClick={() => onOpen(i)}>
          <strong>{i.raw_text}</strong>
          <span className="small muted">
            발견 {i.card_count} · 묶음 {i.cluster_count} · 문제 정의 {i.definition_count}
          </span>
        </button>
      ))}
      <GardenExtras />
    </section>
  );
}

function Journey({
  idea,
  onBack,
  onStage,
  memoRev,
}: {
  idea: Idea;
  onBack: () => void;
  onStage: (s: FlowStage | null) => void;
  memoRev: number;
}) {
  // 마지막으로 보던 단계로. 처음 여는 주제면 진행 상황에 맞는 단계로
  const [stage, setStage] = useSaved<Stage>(`idea-${idea.id}-stage`, () =>
    idea.definition_count > 0 ? "grow" : idea.cluster_count > 0 ? "define" : "discover",
  );
  const [growStep, setGrowStep] = useState<"develop" | "deliver">("develop");
  useEffect(() => {
    onStage(stage === "grow" ? growStep : stage);
  }, [stage, growStep]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onStage(null), []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <section>
      <button className="link" onClick={onBack}>
        ← 키우는 아이디어
      </button>
      <div className="seed">
        <span className="small muted">키우는 중</span>
        <p>{idea.raw_text}</p>
      </div>
      <div className="seg stages">
        {STAGES.map((s) => (
          <button key={s.key} className={stage === s.key ? "on" : ""} onClick={() => setStage(s.key)}>
            {s.label}
          </button>
        ))}
      </div>
      {stage === "discover" && <Discover idea={idea} memoRev={memoRev} onNext={() => setStage("define")} />}
      {stage === "define" && <Define idea={idea} memoRev={memoRev} onGoGrow={() => setStage("grow")} />}
      {stage === "grow" && <Grow ideaId={idea.id} nav={{ onGoStage: setStage, onStep: setGrowStep }} />}
    </section>
  );
}
