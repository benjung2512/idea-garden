import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { Answer, Choice, Focus, Loading } from "../components/Focus";
import { looksGuess, looksStuck } from "../components/StuckHelp";
import Unstick from "../components/Unstick";
import type { Card, Idea, Lens, Mission, MissionKind, Question } from "../types";
import { LENSES, LENS_KO } from "../types";
import { UNSTICK, MISSION_KINDS, missionTemplate } from "../stuck";
import { useSaved } from "../resume";

type Screen =
  | { s: "q" }
  | { s: "stuck"; q: Question }
  | { s: "offer"; q: Question }
  | { s: "mKind"; q?: Question }
  | { s: "mNew"; kind: Exclude<MissionKind, "try">; q?: Question }
  | { s: "mDo"; m: Mission }
  | { s: "cards" }
  | { s: "ready" };

/** 정의로 넘어가자고 권하는 기준 (규칙만, AI 판단 없음): 카드 5장 이상 + 다섯 갈래 중 4갈래 이상, 또는 카드 8장 이상.
 * 기준 전이라도 카드가 한 장이라도 있으면 사용자가 직접 넘어갈 수 있다. */
const READY_CARDS = 5;
const READY_LENSES = 4;
const READY_CARDS_ANY = 8;
/** "조금 더 모을게요" 뒤에는 카드가 이만큼 더 모이면 다시 권한다 */
const ASK_AGAIN_AFTER = 3;
const snoozeKey = (ideaId: number) => `idea-garden-discover-ready-${ideaId}`;
function readSnooze(ideaId: number): number | null {
  try {
    const v = localStorage.getItem(snoozeKey(ideaId));
    return v === null ? null : Number(v);
  } catch {
    return null;
  }
}

const lensOf = (q: Question) => (q.raw_output?.lens as Lens | undefined) ?? "assumption";
const open = (q?: Question) => !!q && !q.answer_text && q.feedback !== "skip";

/**
 * 발견: 한 화면에 질문 하나. 답은 말 그대로 카드가 되고, 짐작이 섞이면 현장 미션 한 장을 권한다.
 * 모은 카드·남은 미션·다음 단계는 아래 작은 링크로만.
 */
/** 평소 적던 쪽과 먼 카드였으면 알려 준다. 생각의 좋고 나쁨이 아니라 '어디로 가 봤는지'만 말한다. */
function savedNote(base: string, card: Card) {
  return card.new_area_reward ? `${base} · 🧭 평소와 다른 영역을 밟았어요 (리워드 +${card.new_area_reward})` : base;
}

export default function Discover({
  idea,
  onNext,
  memoRev,
  fromMap,
}: {
  idea: Idea;
  onNext: () => void;
  memoRev: number;
  /** 마인드맵에서 한꺼번에 가져온 카드 수. null이면 아직 읽는 중 */
  fromMap: number | null;
}) {
  const [qs, setQs] = useState<Question[] | null>(null);
  const [cards, setCards] = useState<Card[]>([]);
  const [missions, setMissions] = useState<Mission[]>([]);
  const [screen, setScreen] = useSaved<Screen>(`idea-${idea.id}-discover-screen`, { s: "q" }); // 마지막으로 보던 화면
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const asking = useRef(false);
  /** 마지막으로 "조금 더 모을게요"를 누른 때의 카드 수 (null이면 아직 권한 적 없음) */
  const [snoozedAt, setSnoozedAt] = useState<number | null>(() => readSnooze(idea.id));

  useEffect(() => {
    api.discoverList(idea.id).then(setQs);
    api.missions(idea.id).then(setMissions);
  }, [idea.id]);

  useEffect(() => {
    api.cards(idea.id).then(setCards);
  }, [idea.id, memoRev]);

  const current = qs?.[qs.length - 1];

  // 열린 질문이 없으면 다음 질문을 받아 온다
  useEffect(() => {
    if (qs && screen.s === "q" && !open(current)) ask();
  }, [qs, screen.s]); // eslint-disable-line react-hooks/exhaustive-deps

  async function ask() {
    if (asking.current) return;
    asking.current = true;
    setError("");
    try {
      const q = await api.discoverAsk(idea.id);
      setQs((xs) => [...(xs ?? []), q]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "질문을 가져오지 못했어요");
    } finally {
      asking.current = false;
    }
  }

  // 다섯 갈래 중 답한 갈래 (질문에 답했거나 그 갈래 카드가 있으면)
  const covered = new Set<Lens>([
    ...(qs ?? []).filter((q) => q.answer_text).map(lensOf),
    ...cards.map((c) => c.lens).filter((l): l is Lens => !!l),
  ]);
  const missingLenses = LENSES.filter((l) => !covered.has(l.key)).map((l) => l.label);
  // 메모는 세지 않는다: 자유롭게 적었다고 "넘어가자"는 제안이 앞당겨지면 안 된다
  // 맵에서 가져온 카드도 세지 않는다: 문제를 찾으러 오자마자 넘어가라고 하지 않게
  const counted = Math.max(0, cards.filter((c) => c.source !== "memo").length - (fromMap ?? 0));
  const ready = (counted >= READY_CARDS && covered.size >= READY_LENSES) || counted >= READY_CARDS_ANY;
  const suggestNow = fromMap !== null && ready && (snoozedAt === null || counted >= snoozedAt + ASK_AGAIN_AFTER);

  // 기준을 넘으면 질문 대신 "이제 넘어가도 될 것 같아요" 한 장을 보여 준다
  useEffect(() => {
    if (qs && screen.s === "q" && suggestNow) setScreen({ s: "ready" });
  }, [qs, counted, screen.s, suggestNow]);

  function snooze() {
    setSnoozedAt(counted);
    try {
      localStorage.setItem(snoozeKey(idea.id), String(counted));
    } catch {
      /* 저장이 안 되면 이번 화면에서만 */
    }
    setScreen({ s: "q" });
  }

  const replaceQ = (q: Question) => setQs((xs) => (xs ?? []).map((x) => (x.id === q.id ? q : x)));
  const todo = missions.filter((m) => m.status === "todo");

  async function answer(q: Question, text: string) {
    if (looksStuck(text)) {
      setScreen({ s: "stuck", q });
      return;
    }
    const nq = await api.answer(q.id, text);
    const card = await api.addCard(idea.id, text, { question_log_id: q.id });
    setCards((cs) => [card, ...cs]);
    setNote(savedNote("📌 답을 카드로 저장했어요", card));
    replaceQ(nq);
    setScreen(lensOf(q) === "verify" || looksGuess(text) ? { s: "offer", q: nq } : { s: "q" });
  }

  const links = (
    <>
      {todo.length > 0 && (
        <button className="link small" onClick={() => setScreen({ s: "mDo", m: todo[0] })}>
          현장 미션 결과 적기 ({todo.length})
        </button>
      )}
      <button className="link small" onClick={() => (setNote(""), setScreen({ s: "cards" }))}>
        모은 카드 {cards.length}장
      </button>
      {cards.length > 0 && (
        <button className="link small" onClick={onNext}>
          문제 정하러 가기
        </button>
      )}
    </>
  );

  // ---------------- 화면 ----------------

  if (screen.s === "ready")
    return (
      <Focus
        note={note}
        kicker="문제 찾기 · 신선의 제안"
        title="이제 풀 문제를 정해도 될 것 같아요"
        sub={
          <>
            카드 {cards.length}장을 모았고, 다섯 갈래 중 {covered.size}갈래를 살펴봤어요.
            {missingLenses.length > 0 && <> 아직 안 본 갈래: {missingLenses.join(", ")}.</>}
            {todo.length > 0 && <> 남은 현장 미션 {todo.length}개는 문제를 정하면서 해도 괜찮아요.</>}
            <br />
            다음 단계에서는 모은 카드를 비슷한 것끼리 묶고, 그중 하나를 깊이 파고들어요.
          </>
        }
        links={
          <button className="link small" onClick={() => (setNote(""), setScreen({ s: "cards" }))}>
            모은 카드 {cards.length}장 보기
          </button>
        }
      >
        <button className="primary wide" onClick={onNext}>
          문제 정하러 가기
        </button>
        <Choice hint={`질문을 더 받아요. 카드가 ${ASK_AGAIN_AFTER}장 더 모이면 다시 알려 드릴게요`} onClick={snooze}>
          조금 더 모을게요
        </Choice>
      </Focus>
    );

  if (screen.s === "stuck")
    return (
      <Unstick
        kicker="문제 찾기 · 쉽게 묻기"
        stuck={screen.q.question_text}
        fixed={UNSTICK.discover}
        load={() => api.unstick(screen.q.id)}
        button="답하기"
        onAnswer={async (text, easier) => {
          // 답은 실제로 답한 질문에 붙이고, 막혔던 질문은 넘긴다
          const card = await api.addCard(idea.id, text, { question_log_id: (easier ?? screen.q).id });
          if (easier) await api.answer(easier.id, text);
          const passed = await (easier ? api.feedback(screen.q.id, "skip") : api.answer(screen.q.id, text));
          setCards((cs) => [card, ...cs]);
          setNote(savedNote("📌 답을 카드로 저장했어요", card));
          replaceQ(passed);
          setScreen(lensOf(screen.q) === "verify" || looksGuess(text) ? { s: "offer", q: screen.q } : { s: "q" });
        }}
        links={
          <>
            <button className="link small" onClick={() => setScreen({ s: "q" })}>
              돌아가기
            </button>
            <button className="link small" onClick={() => setScreen({ s: "mKind", q: screen.q })}>
              직접 겪은 적이 없어요 → 현장 미션
            </button>
          </>
        }
      />
    );

  if (screen.s === "offer")
    return (
      <Focus
        note={note}
        kicker="문제 찾기 · 현장 미션"
        title="이 답, 직접 확인해 볼까요?"
        sub="앱 밖에서 묻고, 찾아보고, 지켜본 것이 가장 좋은 재료가 돼요."
        links={
          <button className="link small" onClick={() => setScreen({ s: "q" })}>
            아니요, 다음 질문
          </button>
        }
      >
        {MISSION_KINDS.map((k) => (
          <Choice key={k.key} onClick={() => setScreen({ s: "mNew", kind: k.key, q: screen.q })}>
            {k.emoji} {k.label}
          </Choice>
        ))}
      </Focus>
    );

  if (screen.s === "mKind")
    return (
      <Focus
        kicker="문제 찾기 · 현장 미션"
        title="어떤 방법으로 확인해 볼까요?"
        links={
          <button className="link small" onClick={() => setScreen({ s: "q" })}>
            돌아가기
          </button>
        }
      >
        {MISSION_KINDS.map((k) => (
          <Choice key={k.key} onClick={() => setScreen({ s: "mNew", kind: k.key, q: screen.q })}>
            {k.emoji} {k.label}
          </Choice>
        ))}
      </Focus>
    );

  if (screen.s === "mNew") {
    const k = MISSION_KINDS.find((x) => x.key === screen.kind)!;
    return (
      <Focus
        kicker={`현장 미션 · ${k.emoji} ${k.label}`}
        title="미션"
        sub="내 상황에 맞게 고쳐 써도 돼요."
        links={
          <button className="link small" onClick={() => setScreen({ s: "q" })}>
            그만두기
          </button>
        }
      >
        <Answer
          key={screen.kind}
          initial={missionTemplate(screen.kind, idea.raw_text, screen.q?.question_text)}
          button="미션으로 남기기"
          onSubmit={async (text) => {
            const m = await api.addMission(idea.id, { kind: screen.kind, text, question_log_id: screen.q?.id });
            setMissions((ms) => [...ms, m]);
            setNote("🗺️ 미션으로 남겼어요. 해 보고 나서 결과를 적어 주세요.");
            setScreen({ s: "q" });
          }}
        />
      </Focus>
    );
  }

  if (screen.s === "mDo") {
    const m = screen.m;
    const k = MISSION_KINDS.find((x) => x.key === m.kind);
    const after = () => {
      const rest = todo.filter((x) => x.id !== m.id);
      return rest.length ? ({ s: "mDo", m: rest[0] } as Screen) : ({ s: "q" } as Screen);
    };
    return (
      <Focus
        kicker={k ? `현장 미션 · ${k.emoji} ${k.label}` : "먼저 해 볼 일"}
        title={m.text}
        links={
          <>
            <button className="link small" onClick={() => setScreen({ s: "q" })}>
              나중에 할게요
            </button>
            <button
              className="link small"
              onClick={async () => {
                const nm = await api.editMission(m.id, { status: "dropped" });
                setMissions((ms) => ms.map((x) => (x.id === nm.id ? nm : x)));
                setScreen(after());
              }}
            >
              안 할래요
            </button>
          </>
        }
      >
        <Answer
          key={m.id}
          placeholder="해 보고 알게 된 것 (들은 말, 본 장면 그대로)"
          button="카드로 심기"
          onSubmit={async (text) => {
            const nm = await api.editMission(m.id, { result: text, status: "done" });
            setMissions((ms) => ms.map((x) => (x.id === nm.id ? nm : x)));
            setCards(await api.cards(idea.id));
            setNote("📌 미션 결과를 카드로 저장했어요");
            setScreen(after());
          }}
        />
      </Focus>
    );
  }

  if (screen.s === "cards")
    return (
      <Focus
        kicker="문제 찾기"
        title={`모은 카드 ${cards.length}장`}
        note={note}
        links={
          <button className="link small" onClick={() => (setNote(""), setScreen({ s: "q" }))}>
            질문으로 돌아가기
          </button>
        }
      >
        <ul className="plain-list">
          {cards.map((c) => (
            <li key={c.id}>
              {c.text}
              {c.lens && <span className="muted small"> · {LENS_KO[c.lens]}</span>}
              {c.source === "memo" && <span className="muted small"> · 메모</span>}
            </li>
          ))}
        </ul>
        <Answer
          placeholder="직접 떠오른 불편함·관찰"
          button="카드 하나 더 적기"
          onSubmit={async (text) => {
            const c = await api.addCard(idea.id, text);
            setCards((cs) => [c, ...cs]);
            setNote(c.new_area_reward ? savedNote("📌 카드를 심었어요", c) : "");
          }}
        />
      </Focus>
    );

  // 기본: 질문 한 장
  if (error)
    return (
      <Focus title="질문을 가져오지 못했어요" sub={error} links={links}>
        <button className="ghost" onClick={ask}>
          다시 받기
        </button>
      </Focus>
    );
  if (!open(current)) return <Loading />;
  const q = current!;
  return (
    <Focus
      note={note}
      kicker={`문제 찾기 · ${LENS_KO[lensOf(q)]}`}
      title={q.question_text}
      links={
        <>
          <button className="link small" onClick={() => setScreen({ s: "stuck", q })}>
            막혔어요
          </button>
          <button
            className="link small"
            onClick={async () => {
              replaceQ(await api.feedback(q.id, "skip"));
              setNote("");
            }}
          >
            다른 질문
          </button>
          {links}
        </>
      }
    >
      <Answer key={q.id} button="답하기" onSubmit={(t) => answer(q, t)} />
    </Focus>
  );
}
