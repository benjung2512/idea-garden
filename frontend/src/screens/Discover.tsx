import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { Answer, Choice, Focus, Loading, StuckScreen } from "../components/Focus";
import { looksGuess, looksStuck } from "../components/StuckHelp";
import type { Card, Idea, Lens, Mission, MissionKind, Question } from "../types";
import { LENS_KO } from "../types";
import { DISCOVER_TOOLS, MISSION_KINDS, missionTemplate } from "../stuck";

type Screen =
  | { s: "q" }
  | { s: "stuck"; q: Question }
  | { s: "offer"; q: Question }
  | { s: "mKind"; q?: Question }
  | { s: "mNew"; kind: MissionKind; q?: Question }
  | { s: "mDo"; m: Mission }
  | { s: "cards" };

const lensOf = (q: Question) => (q.raw_output?.lens as Lens | undefined) ?? "assumption";
const open = (q?: Question) => !!q && !q.answer_text && q.feedback !== "skip";

/**
 * 발견: 한 화면에 질문 하나. 답은 말 그대로 카드가 되고, 짐작이 섞이면 현장 미션 한 장을 권한다.
 * 모은 카드·남은 미션·다음 단계는 아래 작은 링크로만.
 */
export default function Discover({ idea, onNext }: { idea: Idea; onNext: () => void }) {
  const [qs, setQs] = useState<Question[] | null>(null);
  const [cards, setCards] = useState<Card[]>([]);
  const [missions, setMissions] = useState<Mission[]>([]);
  const [screen, setScreen] = useState<Screen>({ s: "q" });
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const asking = useRef(false);

  useEffect(() => {
    api.discoverList(idea.id).then(setQs);
    api.cards(idea.id).then(setCards);
    api.missions(idea.id).then(setMissions);
  }, [idea.id]);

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
    setNote("📌 답을 카드로 저장했어요");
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
      <button className="link small" onClick={() => setScreen({ s: "cards" })}>
        모은 카드 {cards.length}장
      </button>
      {cards.length >= 3 && (
        <button className="link small" onClick={onNext}>
          충분히 모았어요 → 정의
        </button>
      )}
    </>
  );

  // ---------------- 화면 ----------------

  if (screen.s === "stuck")
    return (
      <StuckScreen
        kicker="발견 · 막혔을 때"
        tools={DISCOVER_TOOLS(() => setScreen({ s: "mKind", q: screen.q }))}
        onClose={() => setScreen({ s: "q" })}
      />
    );

  if (screen.s === "offer")
    return (
      <Focus
        note={note}
        kicker="발견 · 현장 미션"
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
        kicker="발견 · 현장 미션"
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
        kicker={`현장 미션 · ${k?.emoji ?? ""} ${k?.label ?? ""}`}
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
        kicker="발견"
        title={`모은 카드 ${cards.length}장`}
        links={
          <button className="link small" onClick={() => setScreen({ s: "q" })}>
            질문으로 돌아가기
          </button>
        }
      >
        <ul className="plain-list">
          {cards.map((c) => (
            <li key={c.id}>
              {c.text}
              {c.lens && <span className="muted small"> · {LENS_KO[c.lens]}</span>}
            </li>
          ))}
        </ul>
        <Answer
          placeholder="직접 떠오른 불편함·관찰"
          button="카드 하나 더 적기"
          onSubmit={async (text) => {
            const c = await api.addCard(idea.id, text);
            setCards((cs) => [c, ...cs]);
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
      kicker={`발견 · ${LENS_KO[lensOf(q)]}`}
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
