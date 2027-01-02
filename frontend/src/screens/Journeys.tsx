import { useEffect, useState } from "react";
import { api, ApiError, IS_DEMO } from "../api";
import type { Idea, IdeaMap } from "../types";
import Quick from "./Quick";
import Discover from "./Discover";
import Define from "./Define";
import Grow, { GardenExtras } from "./Grow";
import SparkButton from "../components/SparkButton";
import MapCards, { carried } from "./MapCards";
import { CARRY_MAX } from "../mapfold";
import { saveNow, useSaved } from "../resume";

export type JourneyStage = "discover" | "define" | "grow";
type Stage = JourneyStage;
type FlowStage = import("../types").Stage;

const STAGES: { key: Stage; label: string }[] = [
  { key: "discover", label: "1. 문제 찾기" },
  { key: "define", label: "2. 문제 정하기" },
  { key: "grow", label: "3. 아이디어 만들기" },
];

/** 키우기 탭: 키우는 중인 기록 목록 → 하나를 열면 문제 찾기 → 문제 정하기 → 해결책 만들기 */
export default function Journeys({
  open,
  onOpen,
  onStage,
  onMeeting,
  onMap,
  memoRev,
}: {
  open: Idea | null;
  onMeeting: (id: number) => void;
  onMap: (mapId: number) => void;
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

  if (open) return <Journey idea={open} onBack={() => onOpen(null)} onStage={onStage} onMeeting={onMeeting} onMap={onMap} memoRev={memoRev} />;

  return (
    <section>
      <h3>키우는 주제</h3>
      {ideas.length === 0 && <p className="empty">마인드맵에서 가지 하나를 골라 시작하거나, 기록하기 탭에서 “바로 키우기”를 눌러 주세요.</p>}
      {ideas.map((i) => (
        <button key={i.id} className="def-item journey-item" onClick={() => onOpen(i)}>
          <strong>{i.raw_text}</strong>
          <span className="small muted">
            카드 {i.card_count} · 묶음 {i.cluster_count} · 풀 문제 {i.definition_count}
          </span>
        </button>
      ))}
      <GardenExtras />
    </section>
  );
}

function Journey(props: JourneyProps) {
  const { idea, onBack, onStage, onMeeting, onMap } = props;
  // 새로 시작한 주제는 추천을 모으고 고르는 짧은 길로 연다. 전부터 질문에 답하며 키우던 주제는 그대로 둔다
  const [way, setWay] = useSaved<"quick" | "long">(`idea-${idea.id}-way`, () => (idea.quick && !IS_DEMO ? "quick" : "long"));
  if (way === "quick")
    return (
      <Quick
        idea={idea}
        onBack={onBack}
        onStage={onStage}
        onMeeting={onMeeting}
        onMap={onMap}
        onLong={(stage) => {
          saveNow(`idea-${idea.id}-stage`, stage);
          setWay("long");
        }}
      />
    );
  return <Long {...props} onQuick={IS_DEMO || (idea.from_item && !idea.quick) ? undefined : () => setWay("quick")} />;
}

interface JourneyProps {
  idea: Idea;
  onBack: () => void;
  onStage: (s: FlowStage | null) => void;
  onMeeting: (id: number) => void;
  onMap: (mapId: number) => void;
  memoRev: number;
}

/** 긴 길: 단계마다 질문에 답하며 직접 적는다 */
function Long({
  idea,
  onBack,
  onStage,
  memoRev,
  onQuick,
  onMeeting,
}: {
  onQuick?: () => void;
  onMeeting: (id: number) => void;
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
  const [from, setFrom] = useState<IdeaMap | null>(); // undefined면 아직 읽는 중. 이 주제가 시작된 마인드맵
  const [sorting, setSorting] = useState(false); // 맵에서 온 생각을 고르는 중
  const [mapRev, setMapRev] = useState(0);
  useEffect(() => {
    api.ideaMap(idea.id).then(setFrom, () => setFrom(null));
  }, [idea.id, mapRev]);
  const [error, setError] = useState("");
  /** 회의 안건의 문제를 정했으면 그 안건의 아이디어 화면으로 돌아간다 */
  async function toIdeas() {
    if (!idea.from_item) return setStage("grow");
    setError("");
    try {
      const m = await api.problemFound(idea.from_item);
      saveNow(`meeting-${m.id}-board`, { item: idea.from_item, way: "ideas" });
      onMeeting(m.id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 다시 눌러 주세요.");
    }
  }
  const count = from ? carried(from).length : 0;
  useEffect(() => {
    onStage(stage === "grow" ? growStep : stage);
  }, [stage, growStep]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => onStage(null), []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <section>
      <button className="link" onClick={onBack}>
        ← 키우는 주제
      </button>
      <div className="seed">
        <span className="small muted">키우는 중</span>
        <p>{idea.raw_text}</p>
      </div>
      {onQuick && (
        <button className="link small" onClick={onQuick}>
          추천에서 골라 빠르게 하기
        </button>
      )}
      <div className="seg stages">
        {STAGES.filter((s) => !idea.from_item || s.key !== "grow").map((s) => (
          <button key={s.key} className={stage === s.key ? "on" : ""} onClick={() => (setSorting(false), setStage(s.key))}>
            {s.label}
          </button>
        ))}
      </div>
      {from && !sorting && stage !== "grow" && from.map.nodes.length > 1 && (
        <button className="todo-line" onClick={() => setSorting(true)}>
          {count > CARRY_MAX ? `맵에서 온 생각 ${count}개 중 다룰 것 고르기` : "마인드맵에서 생각 더 가져오기"} <span aria-hidden>→</span>
        </button>
      )}
      {sorting && from && (
        <MapCards
          idea={idea}
          from={from}
          onClose={() => setSorting(false)}
          onDone={() => {
            setSorting(false);
            setMapRev((r) => r + 1);
          }}
        />
      )}
      {!sorting && stage === "discover" && <Discover idea={idea} fromMap={from === undefined ? null : count} memoRev={memoRev} onNext={() => setStage("define")} />}
      {!sorting && stage === "define" && <Define idea={idea} memoRev={memoRev} onGoGrow={toIdeas} />}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {!sorting && stage === "grow" && <Grow ideaId={idea.id} nav={{ onGoStage: setStage, onStep: setGrowStep }} />}
    </section>
  );
}
