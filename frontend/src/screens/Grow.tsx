import { useEffect, useRef, useState } from "react";
import { api, ApiError, type RewardInfo } from "../api";
import Scale from "../components/Scale";
import OneLine from "../components/OneLine";
import FeedCard from "../components/FeedCard";
import { Answer, Choice, Focus, Loading, StuckScreen } from "../components/Focus";
import TrialLink from "../components/TrialLink";
import { looksStuck } from "../components/StuckHelp";
import type { Definition, FailStage, FeedItem, OneLineCard, Question, Score, Solution, SolutionTest } from "../types";
import { SCAMPER_KO } from "../types";
import { DELIVER_TOOLS, DEVELOP_TOOLS, WIDEN_QUESTIONS } from "../stuck";
import { loadSaved, saveNow, useSaved } from "../resume";

export interface GrowNav {
  /** 테스트가 실패했을 때 발견·정의 단계로 돌아가기 */
  onGoStage: (s: "discover" | "define") => void;
  /** 지금 발전(develop)인지 전달(deliver)인지 위로 알려 준다 (떠오른 아이디어 출처) */
  onStep: (s: "develop" | "deliver") => void;
}

/** 키우기: 문제 정의 → Develop(해결책·SCAMPER) → Deliver(NUF·가정·한 문장 카드) */
/** 발전·전달 단계: 이 주제에서 정의한 문제마다 해결책 → 고르기 → 한 문장 카드 */
export default function Grow({ ideaId, nav }: { ideaId: number; nav: GrowNav }) {
  const [defs, setDefs] = useState<Definition[]>([]);
  // 열어 둔 문제 정의는 번호로 남겨 두고, 다시 열면 그 문제로 바로 들어간다
  const [openId, setOpenId] = useSaved<number | null>(`idea-${ideaId}-def`, null);
  const open = defs.find((d) => d.id === openId) ?? null;
  const setOpen = (d: Definition | null) => setOpenId(d?.id ?? null);
  const [loaded, setLoaded] = useState(false);

  function reload() {
    api.definitions(ideaId).then((ds) => {
      setDefs(ds);
      setLoaded(true);
    });
  }
  useEffect(reload, [ideaId]);

  if (!loaded && openId !== null) return <Loading text="불러오는 중…" />;

  if (open) {
    return (
      <DefinitionWork
        def={open}
        nav={nav}
        onBack={() => {
          setOpen(null);
          reload();
        }}
      />
    );
  }

  return (
    <section>
      <h3>풀 문제</h3>
      {defs.length === 0 && (
        <p className="empty">문제 정하기에서 묶음을 들여다보고 풀 문제를 저장하면 여기에 나타나요.</p>
      )}
      {defs.map((d) => (
        <button key={d.id} className="def-item" onClick={() => setOpen(d)}>
          <span className="small muted">
            {d.source === "mindmap" ? `마인드맵에서 바로 온 문제 · ${d.need}` : d.source === "quick" ? `추천에서 고른 문제 · ${d.need}` : `${d.who}는 ${d.need}이 필요하다`}
          </span>
          <strong>{d.hmw_text}</strong>
        </button>
      ))}
    </section>
  );
}

/** 키우기 탭 아래: 지금까지 심은 한 문장 카드 + 예시 사례 둘러보기 */
export function GardenExtras() {
  const [gallery, setGallery] = useState<OneLineCard[]>([]);
  useEffect(() => {
    api.gallery().then(setGallery);
  }, []);
  return (
    <>
      {gallery.length > 0 && (
        <>
          <h3>내 정원</h3>
          <div className="gallery">
            {gallery.map((c) => (
              <OneLine key={c.id} sentence={c.sentence} style={c.style} />
            ))}
          </div>
        </>
      )}
      <Browse />
    </>
  );
}

// ---------------- 발전·전달: 한 화면에 생각 하나 ----------------

const FAIL_OPTIONS: { key: FailStage; label: string; hint: string }[] = [
  { key: "develop", label: "문제 해결로", hint: "다른 아이디어를 테스트해요" },
  { key: "define", label: "문제 정하기로", hint: "풀 문제를 다시 봐요" },
  { key: "discover", label: "문제 인식으로", hint: "사람과 상황을 더 알아봐요" },
];
const FAIL_KO = Object.fromEntries(FAIL_OPTIONS.map((o) => [o.key, o.label])) as Record<FailStage, string>;
const DAYS = [
  { n: 0, label: "오늘" },
  { n: 3, label: "3일 뒤" },
  { n: 7, label: "1주 뒤" },
  { n: 14, label: "2주 뒤" },
];
const DECISIONS = [
  { key: "keep", label: "유지", hint: "이대로 다듬어 가요" },
  { key: "modify", label: "수정", hint: "바꿔서 다시 해 봐요" },
  { key: "drop", label: "버리기", hint: "이 아이디어는 내려놓아요" },
] as const;
const DECISION_KO = { keep: "유지", modify: "수정", drop: "버리기" } as const;

type TestDraft = { hypothesis: string; audience: string; action: string; success_criterion: string; on_fail: FailStage | null };
const EMPTY_DRAFT: TestDraft = { hypothesis: "", audience: "", action: "", success_criterion: "", on_fail: null };
type TestField = { key: Exclude<keyof TestDraft, "on_fail">; title: string; sub?: string; placeholder: string; examples: string[] };

/** 보여 줄 사람 없이 혼자 찾아보며 확인하는 테스트 (audience 칸에 이 말을 저장한다, backend SOLO_AUDIENCE와 같은 값) */
const SOLO = "혼자 확인";

/** 전달 질문: 가설 → 누구에게 몇 명(또는 혼자 확인) → 무엇을 해 볼지 → 성공 기준. 앞에서 쓴 말을 다음 질문에 이어 붙인다. */
function testFields(def: Definition, d: TestDraft): TestField[] {
  if (d.audience === SOLO) return soloTestFields(def, d);
  return [
    {
      key: "hypothesis",
      title: "이 아이디어가 통하려면 무엇이 사실이어야 하나요?",
      sub: "이게 틀리면 아이디어 전체가 무너지는 것 하나만요.",
      placeholder: "확인할 가설 하나",
      examples: [`${def.who}가 이 방법을 한 번 써 보면 다시 쓰고 싶어 한다`, `${def.who}가 지금 쓰는 방법보다 이게 더 편하다고 느낀다`],
    },
    {
      key: "audience",
      title: "누구에게 보여 줄까요? 몇 명인가요?",
      sub: `누구의 문제: ${def.who}`,
      placeholder: "누구에게, 몇 명",
      examples: [`주변의 ${def.who} 5명`, `${def.who}가 모이는 커뮤니티의 10명`],
    },
    {
      key: "action",
      title: "앱 없이, 무엇을 보여 주거나 대신 해 줄까요?",
      sub: d.audience ? `보여 줄 사람: ${d.audience}` : undefined,
      placeholder: "앱 없이 해 볼 일",
      examples: ["종이에 그린 화면을 보여 주고 반응 보기", "앱 대신 내가 직접 해 주기", "신청 글 하나 올리고 신청한 사람 수 세기"],
    },
    {
      key: "success_criterion",
      title: "해 보기 전에 정해요. 몇 명이 무엇을 하면 성공인가요?",
      sub: "말보다 행동(신청, 클릭, 다시 찾아옴)을 세면 더 믿을 만해요.",
      placeholder: "몇 명 중 몇 명이 무엇을 하면 성공",
      examples: [
        d.audience ? `${d.audience} 중 절반 이상이 실제로 신청한다` : "10명 중 5명 이상이 실제로 신청한다",
        "일주일 안에 3명 이상이 먼저 다시 찾는다",
      ],
    },
  ];
}
/** 혼자 확인: 누구에게 칸은 그대로 두고(SOLO), 할 일과 성공 기준을 혼자 할 수 있는 말로 묻는다. */
function soloTestFields(def: Definition, d: TestDraft): TestField[] {
  const [hypothesis, audience] = testFields(def, { ...d, audience: "" });
  return [
    hypothesis,
    audience,
    {
      key: "action",
      title: "혼자서 무엇을 찾아보거나 해 볼까요?",
      sub: "다른 사람에게 보여 주지 않고도 가설을 확인할 수 있는 일이요.",
      placeholder: "혼자 해 볼 일",
      examples: [
        "비슷한 서비스 3개를 찾아 후기에서 이 불편이 나오는지 보기",
        `${def.who}가 모이는 커뮤니티에서 같은 불편을 말한 글 세기`,
        "일주일 동안 내가 직접 이 방법대로 해 보기",
      ],
    },
    {
      key: "success_criterion",
      title: "해 보기 전에 정해요. 무엇을 찾으면 성공인가요?",
      sub: "숫자로 정해 두면 나중에 판단하기 쉬워요.",
      placeholder: "무엇이 몇 개 나오면 성공",
      examples: ["같은 불편을 말한 글이 10개 이상 있다", "비슷한 서비스 후기 중 3곳 이상에서 이 불편이 나온다", "일주일 중 5일 이상 이 방법을 계속 쓴다"],
    },
  ];
}
const TEST_STEPS = 6; // 칸 4개 + 돌아갈 곳 + 언제
const MET = [
  { key: "yes", label: "기준을 넘었어요" },
  { key: "no", label: "기준에 못 미쳤어요" },
  { key: "unclear", label: "애매해요", hint: "숫자로 세기 어려웠어요" },
] as const;
const MET_KO = { yes: "기준 넘음", no: "기준 못 미침", unclear: "애매함" } as const;

/** 막혔을 때 받은 '생각 넓히기' 질문. id가 없으면 서버에서 받지 못해 보여 주는 고정 문구 */
type WidenQ = { text: string; id?: number; name?: string };

type Screen =
  | { s: "write" }
  | { s: "widen"; q: WidenQ | null }
  | { s: "stuck" }
  | { s: "scamper" }
  | { s: "borrowSimilar" }
  | { s: "list" }
  | { s: "pick" }
  | { s: "nuf" }
  | { s: "test"; sid: number; i: number }
  | { s: "onFail"; sid: number }
  | { s: "days"; sid: number }
  | { s: "planned"; t: SolutionTest }
  | { s: "result"; t: SolutionTest; i: number }
  | { s: "decided"; t: SolutionTest }
  | { s: "deliverStuck"; back: Screen }
  | { s: "card" }
  | { s: "after"; card: OneLineCard }
  | { s: "planted"; card: OneLineCard }
  | { s: "story" };

const DEVELOP_SCREENS = ["write", "widen", "stuck", "scamper", "borrowSimilar", "list"];

/** 남겨 둔 화면을 지금 서버 내용에 맞춘다. 가리키던 해결책·테스트가 사라졌으면 버린다. */
function restoreScreen(saved: Screen | undefined, ss: Solution[], ts: SolutionTest[]): Screen | null {
  if (!saved || typeof saved !== "object" || !("s" in saved)) return null;
  if ((saved.s as string) === "nudge") return { s: "write" }; // 없앤 "적은 방향 이어 가기" 화면에서 멈춘 경우
  if ("sid" in saved && !ss.some((x) => x.id === saved.sid)) return null;
  if ("t" in saved) {
    const t = ts.find((x) => x.id === saved.t.id);
    return t ? { ...saved, t } : null;
  }
  if (saved.s === "deliverStuck") {
    const back = restoreScreen(saved.back, ss, ts);
    return back ? { ...saved, back } : null;
  }
  return saved;
}

function DefinitionWork({ def, nav, onBack }: { def: Definition; nav: GrowNav; onBack: () => void }) {
  const [solutions, setSolutions] = useState<Solution[] | null>(null);
  const [tests, setTests] = useState<SolutionTest[]>([]);
  const [screen, setScreen] = useState<Screen | null>(null);
  const [note, setNote] = useState("");
  // 전달 질문에 적던 칸·고른 해결책도 남겨 두어, 다시 열면 이어서 쓴다
  const [draft, setDraft] = useSaved<TestDraft>(`def-${def.id}-draft`, EMPTY_DRAFT);
  const [picked, setPicked] = useSaved<number | null>(`def-${def.id}-picked`, null);
  // 해결책 칸에 쓰다 만 글: 막혀서 질문을 보러 가도 그대로 가져간다
  const [half, setHalf] = useSaved(`def-${def.id}-half`, "");

  // 처음 열 때: 마지막으로 보던 화면으로. 처음이면 결과를 적을 테스트부터, 아니면 해결책 쓰기
  useEffect(() => {
    api.solutions(def.id).then(async (ss) => {
      setSolutions(ss);
      const ts = (await Promise.all(ss.map((x) => api.tests(x.id)))).flat();
      setTests(ts);
      const saved = restoreScreen(loadSaved<Screen>(`def-${def.id}-screen`), ss, ts);
      const due = ts.find((t) => !t.decision && new Date(t.due_at).getTime() <= Date.now());
      setScreen(saved ?? (due ? { s: "result", t: due, i: 0 } : { s: "write" }));
    });
  }, [def.id]);

  useEffect(() => {
    if (screen) saveNow(`def-${def.id}-screen`, screen);
  }, [screen, def.id]);

  useEffect(() => {
    if (screen) nav.onStep(DEVELOP_SCREENS.includes(screen.s) ? "develop" : "deliver");
  }, [screen?.s]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!solutions || !screen) return <Loading text="불러오는 중…" />;

  const sol = (id: number) => solutions.find((x) => x.id === id);
  async function add(text: string, qid?: number, type?: string) {
    const s = await api.addSolution(def.id, text, qid, type);
    setSolutions((ss) => [...(ss ?? []), s]);
    setNote(`🌱 아이디어를 심었어요 (${solutions!.length + 1}개)`);
  }
  /** 아이디어를 고르면 그대로 결론이 된다. 시험은 결론 화면에서 하고 싶을 때만 (2027-01-02 사용자 결정) */
  async function end(s: Solution) {
    setNote("");
    try {
      const last = (await api.cardVersions(def.id))[0];
      const card =
        last?.solution_ids.length === 1 && last.solution_ids[0] === s.id ? last : await api.saveCard(def.id, { sentence: s.text.slice(0, 200), solution_ids: [s.id], style: { theme: "forest", emoji: "🌱" } });
      if (picked !== s.id) setDraft(EMPTY_DRAFT);
      setPicked(s.id);
      setScreen({ s: "planted", card });
    } catch (e) {
      setNote(e instanceof ApiError ? e.message : "저장하지 못했어요. 다시 눌러 주세요.");
    }
  }
  const replaceTest = (t: SolutionTest) => setTests((ts) => (ts.some((x) => x.id === t.id) ? ts.map((x) => (x.id === t.id ? t : x)) : [...ts, t]));
  const backToList = (
    <button className="link small" onClick={onBack}>
      ← 풀 문제 목록
    </button>
  );
  const toWrite = (
    <button className="link small" onClick={() => setScreen({ s: "write" })}>
      아이디어 쓰기로
    </button>
  );
  const open = tests.filter((t) => !t.decision);

  /** "어디로 돌아갈까요?" 선택지마다, 그 단계에서 내가 썼던 말을 그대로 보여 준다. */
  function failHint(key: FailStage, sid?: number): string {
    if (key === "define") return `풀 문제: ${def.hmw_text}`;
    if (key === "discover") return `${def.who}의 상황을 더 알아봐요 · 막고 있던 것: ${def.insight}`;
    const others = solutions!.filter((x) => x.id !== sid);
    if (!others.length) return "새 아이디어를 더 떠올려요";
    return `다른 아이디어: ${others[0].text}${others.length > 1 ? ` 외 ${others.length - 1}개` : ""}`;
  }

  switch (screen.s) {
    case "write":
      return (
        <Focus
          note={note}
          kicker={`아이디어 만들기 · 아이디어 ${solutions.length}개`}
          title={def.hmw_text}
          sub={solutions.length ? "더 떠오르는 대로 적어 보세요." : "떠오르는 아이디어부터 자유롭게 적어 보세요."}
          links={
            <>
              {solutions.length > 0 && (
                <button className="link small" onClick={() => setScreen({ s: "list" })}>
                  심은 아이디어 {solutions.length}개
                </button>
              )}
              {solutions.length > 0 && (
                <button className="link small" onClick={() => setScreen({ s: "pick" })}>
                  충분해요 → 하나 고르기
                </button>
              )}
              {open.length > 0 && (
                <button className="link small" onClick={() => setScreen({ s: "result", t: open[0], i: 0 })}>
                  테스트 결과 적기 ({open.length})
                </button>
              )}
              {tests.length > 0 && (
                <button className="link small" onClick={() => setScreen({ s: "story" })}>
                  지금까지의 이야기
                </button>
              )}
              {backToList}
            </>
          }
        >
          <Answer
            initial={half}
            onText={setHalf}
            placeholder="아이디어 하나 (엉뚱해도, 앱이 아니어도 괜찮아요)"
            button="심기"
            onSubmit={(t) => {
              if (!looksStuck(t)) return add(t);
              setHalf("");
              setScreen({ s: "widen", q: null });
            }}
          />
          <button className="ghost wide" onClick={() => setScreen({ s: "widen", q: null })}>
            막혔어요 → 질문 받기
          </button>
        </Focus>
      );

    case "widen":
      return (
        <WidenFocus
          def={def}
          q={screen.q}
          setQ={(q) => setScreen({ s: "widen", q })}
          half={half}
          onHalf={setHalf}
          onUse={async (t, qid) => {
            await add(t, qid);
            setHalf("");
            setScreen({ s: "write" }); // 다시 내 생각부터. 또 막히면 그때 질문을 받는다
          }}
          links={
            <>
              <button className="link small" onClick={() => setScreen({ s: "stuck" })}>
                다른 도구 보기
              </button>
              {toWrite}
            </>
          }
        />
      );

    case "stuck":
      return (
        <StuckScreen
          kicker="아이디어 만들기 · 막혔을 때"
          onClose={() => setScreen({ s: "write" })}
          tools={DEVELOP_TOOLS(
            () => setScreen({ s: "scamper" }),
            () => setScreen({ s: "borrowSimilar" }),
          )}
        />
      );

    case "scamper":
      return <ScamperFocus def={def} onUse={(t, qid) => add(t, qid)} onBack={() => setScreen({ s: "write" })} />;

    case "borrowSimilar":
      return (
        <Focus kicker="아이디어 만들기 · 비슷한 사례" title="비슷한 문제를 다른 분야는 어떻게 풀었을까요?" links={toWrite}>
          <Similar def={def} />
        </Focus>
      );

    case "list":
      return (
        <Focus kicker="아이디어 만들기" title={`심은 아이디어 ${solutions.length}개`} links={toWrite}>
          <ul className="plain-list">
            {solutions.map((s) => (
              <li key={s.id}>
                {s.text}
                {s.scamper_type && <span className="muted small"> · {SCAMPER_KO[s.scamper_type] ?? s.scamper_type}</span>}
                <button
                  className="x"
                  aria-label="삭제"
                  onClick={async () => {
                    await api.deleteSolution(s.id);
                    setSolutions((ss) => (ss ?? []).filter((x) => x.id !== s.id));
                  }}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        </Focus>
      );

    case "pick":
      return (
        <Focus
          note={note}
          kicker="결론 내기 · 고르기"
          title="어떤 아이디어로 할까요?"
          links={
            <>
              <button className="link small" onClick={() => setScreen({ s: "nuf" })}>
                막혔어요 → 점수로 비교하기
              </button>
              {toWrite}
            </>
          }
        >
          {solutions.map((s) => (
            <Choice
              key={s.id}
              onClick={() => end(s)}
            >
              {s.text}
            </Choice>
          ))}
        </Focus>
      );

    case "nuf":
      return (
        <Focus
          kicker="아이디어 확인하기 · 점수로 비교하기"
          title="새로움 · 유용함 · 실현 가능성을 1~5점으로"
          links={
            <button className="link small" onClick={() => setScreen({ s: "pick" })}>
              고르기로 돌아가기
            </button>
          }
        >
          <Deliver solutions={solutions} />
        </Focus>
      );

    case "deliverStuck":
      return <StuckScreen kicker="아이디어 확인하기 · 막혔을 때" tools={DELIVER_TOOLS} onClose={() => setScreen(screen.back)} />;

    case "test": {
      const fields = testFields(def, draft);
      const f = fields[screen.i];
      return (
        <Focus
          kicker={`아이디어 확인하기 · 가장 작은 테스트 ${screen.i + 1}/${TEST_STEPS}`}
          title={f.title}
          sub={
            <>
              <span className="muted">아이디어: {sol(screen.sid)?.text}</span>
              {f.sub && (
                <>
                  <br />
                  {f.sub}
                </>
              )}
            </>
          }
          links={
            <>
              <button className="link small" onClick={() => setScreen({ s: "deliverStuck", back: screen })}>
                막혔어요
              </button>
              {screen.i > 0 && (
                <button className="link small" onClick={() => setScreen({ ...screen, i: screen.i - 1 })}>
                  이전
                </button>
              )}
              <button className="link small" onClick={() => setScreen({ s: "pick" })}>
                다른 아이디어 고르기
              </button>
            </>
          }
        >
          <Answer
            key={f.key}
            initial={f.key === "audience" && draft.audience === SOLO ? "" : draft[f.key]}
            placeholder={f.placeholder}
            examples={f.examples}
            button="다음"
            onSubmit={(t) => {
              if (looksStuck(t)) return setScreen({ s: "deliverStuck", back: screen });
              setDraft((d) => ({ ...d, [f.key]: t }));
              setScreen(screen.i < fields.length - 1 ? { ...screen, i: screen.i + 1 } : { s: "onFail", sid: screen.sid });
            }}
          />
          {f.key === "audience" && (
            <button
              className="ghost wide"
              onClick={() => {
                setDraft((d) => ({ ...d, audience: SOLO }));
                setScreen({ ...screen, i: screen.i + 1 });
              }}
            >
              보여 줄 사람 없이 혼자 확인할게요
            </button>
          )}
        </Focus>
      );
    }

    case "onFail":
      return (
        <Focus
          kicker={`아이디어 확인하기 · 가장 작은 테스트 5/${TEST_STEPS}`}
          title="기준에 못 미치면 어디로 돌아갈까요?"
          sub={`성공 기준: ${draft.success_criterion}`}
          links={
            <button className="link small" onClick={() => setScreen({ s: "test", sid: screen.sid, i: 3 })}>
              이전
            </button>
          }
        >
          {FAIL_OPTIONS.map((o) => (
            <Choice
              key={o.key}
              hint={failHint(o.key, screen.sid)}
              onClick={() => {
                setDraft((d) => ({ ...d, on_fail: o.key }));
                setScreen({ s: "days", sid: screen.sid });
              }}
            >
              {o.label}
            </Choice>
          ))}
        </Focus>
      );

    case "days":
      return (
        <Focus
          kicker={`아이디어 확인하기 · 가장 작은 테스트 ${TEST_STEPS}/${TEST_STEPS}`}
          title="결과는 언제 물어볼까요?"
          links={
            <button className="link small" onClick={() => setScreen({ s: "onFail", sid: screen.sid })}>
              이전
            </button>
          }
        >
          {DAYS.map((d) => (
            <Choice
              key={d.n}
              onClick={async () => {
                const t = await api.addTest(screen.sid, {
                  hypothesis: draft.hypothesis,
                  audience: draft.audience,
                  action: draft.action,
                  success_criterion: draft.success_criterion,
                  on_fail: draft.on_fail!,
                  check_after_days: d.n,
                });
                replaceTest(t);
                setScreen({ s: "planned", t });
              }}
            >
              {d.label}
            </Choice>
          ))}
        </Focus>
      );

    case "planned": {
      const due = new Date(screen.t.due_at);
      const today = due.getTime() <= Date.now();
      return (
        <Focus
          note={note}
          kicker="아이디어 확인하기 · 테스트 계획"
          title={screen.t.action}
          sub={
            <>
              {screen.t.audience && <>{screen.t.audience === SOLO ? "혼자 확인" : `누구에게: ${screen.t.audience}`} · </>}성공 기준: {screen.t.success_criterion}
              <br />
              {today ? "해 보고 나서 결과를 적어 주세요." : `${due.toLocaleDateString("ko-KR")}에 결과를 물어볼게요.`}
            </>
          }
          links={
            <>
              <button className="link small" onClick={() => setScreen({ s: "pick" })}>
                다른 아이디어도 테스트
              </button>
              {toWrite}
              {backToList}
            </>
          }
        >
          <button className="primary wide" onClick={() => setScreen({ s: "result", t: screen.t, i: 0 })}>
            결과 적기
          </button>
        </Focus>
      );
    }

    case "result": {
      const t = screen.t;
      const later = (
        <button className="link small" onClick={() => setScreen({ s: "write" })}>
          나중에 적을게요
        </button>
      );
      const prevBtn =
        screen.i > 0 ? (
          <button className="link small" onClick={() => setScreen({ s: "result", t, i: screen.i - 1 })}>
            이전
          </button>
        ) : null;
      const kicker = `아이디어 확인하기 · 테스트 결과 ${screen.i + 1}/5`;
      const saveText = (field: "result" | "quote" | "learned") => async (text: string) => {
        const nt = await api.editTest(t.id, { [field]: text });
        replaceTest(nt);
        setScreen({ s: "result", t: nt, i: screen.i + 1 });
      };
      const solo = t.audience === SOLO;
      if (screen.i === 0 && solo)
        return (
          <Focus kicker={kicker} title="찾아보거나 해 보니, 무엇이 몇 개 나왔나요?" sub={`한 일: ${t.action} · 기준: ${t.success_criterion}`} links={later}>
            <Answer key="result" initial={t.result ?? ""} placeholder="숫자 그대로" examples={["같은 불편을 말한 글 12개, 그중 4개는 가격 이야기"]} button="다음" onSubmit={saveText("result")} />
          </Focus>
        );
      if (screen.i === 0)
        return (
          <Focus
            kicker={kicker}
            title={t.audience ? `${t.audience}에게 해 보니, 몇 명이 어떻게 했나요?` : "해 보니, 몇 명이 어떻게 했나요?"}
            sub={`한 일: ${t.action} · 기준: ${t.success_criterion}`}
            links={later}
          >
            <Answer key="result" initial={t.result ?? ""} placeholder="숫자 그대로" examples={[`${t.audience ?? "5명"} 중 2명이 실제로 신청했다`]} button="다음" onSubmit={saveText("result")} />
          </Focus>
        );
      if (screen.i === 1)
        return (
          <Focus
            kicker={kicker}
            title="미리 정한 기준과 비교하면 어떤가요?"
            sub={`기준: ${t.success_criterion} · 결과: ${t.result}`}
            links={<>{prevBtn}{later}</>}
          >
            {MET.map((m) => (
              <Choice
                key={m.key}
                on={t.met === m.key}
                hint={"hint" in m ? m.hint : undefined}
                onClick={async () => {
                  const nt = await api.editTest(t.id, { met: m.key });
                  replaceTest(nt);
                  setScreen({ s: "result", t: nt, i: 2 });
                }}
              >
                {m.label}
              </Choice>
            ))}
          </Focus>
        );
      if (screen.i === 2)
        return (
          <Focus
            kicker={kicker}
            title={solo ? "가장 기억에 남는 글이나 장면은요?" : "가장 기억에 남는 반응이나 말 한마디는요?"}
            sub={solo ? "찾은 글 그대로 옮겨도 좋아요." : "들은 말 그대로, 표정이나 행동도 좋아요."}
            links={
              <>
                <button className="link small" onClick={() => setScreen({ s: "result", t, i: 3 })}>
                  딱히 없어요
                </button>
                {prevBtn}
              </>
            }
          >
            <Answer key="quote" initial={t.quote ?? ""} placeholder={solo ? "찾은 글이나 장면 그대로" : "들은 말 그대로"} examples={solo ? [] : ["“가격부터 보여 주면 좋겠어요”"]} button="다음" onSubmit={saveText("quote")} />
          </Focus>
        );
      if (screen.i === 3)
        return (
          <Focus
            kicker={kicker}
            title="예상과 달랐던 점은 무엇인가요?"
            sub={`처음 가설: ${t.hypothesis}`}
            links={prevBtn}
          >
            <Answer key="learned" initial={t.learned ?? ""} placeholder="새로 알게 된 것" button="다음" onSubmit={saveText("learned")} />
          </Focus>
        );
      return (
        <Focus
          kicker={kicker}
          title="이 아이디어를 어떻게 할까요?"
          sub={`${t.met ? MET_KO[t.met] + " · " : ""}결과: ${t.result}${t.learned ? ` · 배운 것: ${t.learned}` : ""}`}
          links={prevBtn}
        >
          {DECISIONS.map((d) => (
            <Choice
              key={d.key}
              hint={d.key === "keep" ? d.hint : `${d.hint} · 정해 둔 곳: ${FAIL_KO[t.on_fail as FailStage]}`}
              onClick={async () => {
                const nt = await api.editTest(t.id, { decision: d.key });
                replaceTest(nt);
                setScreen({ s: "decided", t: nt });
              }}
            >
              {d.label}
            </Choice>
          ))}
        </Focus>
      );
    }

    case "decided": {
      const t = screen.t;
      const keep = t.decision === "keep";
      const failTo = t.on_fail as FailStage;
      return (
        <Focus
          kicker={`아이디어 확인하기 · ${DECISION_KO[t.decision!]}`}
          title={keep ? "이 아이디어를 한 문장 카드로 남겨 볼까요?" : `정해 둔 대로 ${FAIL_KO[failTo]} 돌아가 볼까요?`}
          sub={
            keep ? undefined : (
              <>
                {failHint(failTo, t.solution_id)}
                {t.learned && (
                  <>
                    <br />
                    가져갈 것: {t.learned}
                  </>
                )}
              </>
            )
          }
          links={
            <>
              {!keep && (
                <button className="link small" onClick={() => setScreen({ s: "card" })}>
                  한 문장 카드 만들기
                </button>
              )}
              {backToList}
            </>
          }
        >
          {keep ? (
            <button
              className="primary wide"
              onClick={() => {
                setPicked(t.solution_id);
                setScreen({ s: "card" });
              }}
            >
              한 문장 카드 만들기
            </button>
          ) : (
            <button
              className="primary wide"
              onClick={() => (failTo === "develop" ? setScreen({ s: "write" }) : nav.onGoStage(failTo))}
            >
              {FAIL_KO[failTo]} 돌아가기
            </button>
          )}
        </Focus>
      );
    }

    case "card":
      return (
        <CardFocus
          def={def}
          solutions={solutions}
          picked={picked}
          onBack={() => setScreen({ s: "write" })}
          onSaved={(card) => setScreen({ s: "after", card })}
        />
      );

    case "after":
      // 한 문장을 저장한 뒤에는 다른 갈래 없이 "심기"만 (2026-12-16 사용자 결정)
      return (
        <Focus kicker="아이디어 확인하기 · 한 문장 카드" title="이 한 문장을 정원에 심을까요?">
          <OneLine sentence={screen.card.sentence} style={screen.card.style} />
          <button className="primary wide" onClick={() => setScreen({ s: "planted", card: screen.card })}>
            🌱 정원에 심기
          </button>
        </Focus>
      );

    case "planted": {
      const chosen = sol(screen.card.solution_ids[0]);
      return (
        <Focus
          kicker="결론이 나왔어요"
          title="🌳 정원에 심었어요"
          sub={`풀 문제: ${def.hmw_text}`}
          links={
            <>
              <button className="link small" onClick={() => setScreen({ s: "card" })}>
                문장 다듬기
              </button>
              <button className="link small" onClick={() => setScreen({ s: "pick" })}>
                다른 아이디어로 바꾸기
              </button>
              {backToList}
            </>
          }
        >
          <OneLine sentence={screen.card.sentence} style={screen.card.style} />
          {chosen && !tests.some((t) => t.solution_id === chosen.id) && (
            <TrialLink key={chosen.id} id={`sol-${chosen.id}`} conclusion={chosen.text} auto load={() => api.solutionTrial(chosen.id)} onStart={() => setScreen({ s: "test", sid: chosen.id, i: 0 })} />
          )}
        </Focus>
      );
    }

    case "story":
      return <Story def={def} links={<>{toWrite}{backToList}</>} />;
  }
}

/**
 * 지금까지의 이야기: 내가 쓴 내용(문제 인식 → 정의 → 해결책 → 테스트 → 한 문장)을 범용 AI가 300자 이내 글로 정리.
 * 리워드를 써야만 쓸 수 있다. 정리에 실패하면 리워드는 쓰지 않는다.
 */
function Story({ def, links }: { def: Definition; links: React.ReactNode }) {
  const [info, setInfo] = useState<RewardInfo | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    api.rewards().then(setInfo);
  }, []);
  if (!info) return <Loading />;
  const enough = info.balance >= info.story_cost;

  if (text)
    return (
      <Focus kicker="아이디어 확인하기 · 지금까지의 이야기" title="내가 적은 내용으로 정리했어요" sub={`남은 리워드 ${info.balance}`} links={links}>
        <pre className="story">{text}</pre>
        <button
          className="primary wide"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(text);
              setCopied(true);
            } catch {
              setCopied(false);
            }
          }}
        >
          {copied ? "복사했어요" : "글 복사하기"}
        </button>
      </Focus>
    );

  return (
    <Focus
      kicker="아이디어 확인하기 · 지금까지의 이야기"
      title="지금까지 적은 내용을 300자 글로 정리할까요?"
      sub={
        <>
          문제 인식부터 테스트까지 내가 쓴 말만으로, 사업계획서에 옮길 수 있게 정리해요. 리워드 {info.story_cost}를 써요 (보유 {info.balance}).
          {!enough && (
            <>
              <br />
              리워드가 부족해요. 아이디어를 하나 기록할 때마다 {info.per_idea}씩, 하루 {info.idea_daily_max}개까지 쌓여요.
              문제 찾기에서 평소 적던 쪽과 다른 영역의 문제 인식을 적으면 {info.new_area}씩 더 쌓여요 (하루 {info.new_area_daily_max}번).
            </>
          )}
        </>
      }
      links={links}
    >
      {error && <p className="error">{error}</p>}
      <button
        className="primary wide"
        disabled={!enough || busy}
        onClick={async () => {
          setBusy(true);
          setError("");
          try {
            const r = await api.story(def.id);
            setText(r.text);
            setInfo({ ...info, balance: r.balance });
          } catch (e) {
            setError(e instanceof ApiError ? e.message : "정리하지 못했어요");
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? "정리하는 중…" : `리워드 ${info.story_cost} 쓰고 정리하기`}
      </button>
    </Focus>
  );
}

/**
 * 막혔을 때 '생각 넓히기' 질문 하나. 풀 문제에 맞는 카드 묶음(backend/config/decks.yaml)을 AI가 골라 다시 쓴 질문이고, 이미 적은 해결책에는 이어 붙이지 않는다 (2026-12-27 사용자 결정).
 * 서버에서 받지 못하면 고정 문구를 쓴다.
 */
function WidenFocus({
  def,
  q,
  setQ,
  half,
  onHalf,
  onUse,
  links,
}: {
  def: Definition;
  q: WidenQ | null;
  setQ: (q: WidenQ) => void;
  half: string;
  onHalf: (t: string) => void;
  onUse: (t: string, qid?: number) => Promise<void>;
  links: React.ReactNode;
}) {
  const [busy, setBusy] = useState(false);

  async function next() {
    setBusy(true);
    const pick = <T,>(xs: T[]) => xs[Math.floor(Math.random() * xs.length)];
    try {
      if (q?.id) await api.feedback(q.id, "skip"); // 넘긴 질문: 좋은 질문 판별 재료
      const fresh = (qs: Question[]) => qs.find((x) => x.id !== q?.id && !x.answer_text && x.feedback !== "skip");
      const all = await api.widenQuestions(def.id);
      const n = fresh(all) ?? fresh(await api.widenQuestions(def.id, true)) ?? pick(all); // 다 보았으면 다른 묶음에서 더
      setQ({ text: n.question_text, id: n.id, name: String(n.raw_output?.deck ? n.raw_output.type : "") });
    } catch {
      setQ({ text: pick(WIDEN_QUESTIONS.filter((x) => x !== q?.text)) });
    } finally {
      setBusy(false);
    }
  }
  const asked = useRef(false); // 개발 모드에서 효과가 두 번 돌아도 질문은 한 번만 받는다
  useEffect(() => {
    if (q || asked.current) return;
    asked.current = true;
    next();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!q || busy) return <Loading text="질문을 고르는 중…" />;
  return (
    <Focus kicker={`아이디어 만들기 · ${q.name || "생각 넓히기"}`} title={q.text} sub={`풀 문제: ${def.hmw_text}`} links={links}>
      <Answer
        key={q.id ?? q.text}
        initial={half}
        onText={onHalf}
        placeholder="이 질문으로 떠오른 아이디어 하나"
        button="심기"
        onSubmit={(t) => {
          if (!looksStuck(t)) return onUse(t, q.id);
          onHalf("");
          return next();
        }}
      />
      <button className="ghost wide" onClick={next}>
        다른 질문 받기
      </button>
    </Focus>
  );
}

/** SCAMPER 카드 한 장. 카드에 답해 해결책을 심으면 바로 다음 카드로 넘어간다. */
function ScamperFocus({ def, onUse, onBack }: { def: Definition; onUse: (t: string, qid: number) => Promise<void>; onBack: () => void }) {
  const [q, setQ] = useState<Question | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [planted, setPlanted] = useState(0); // 이 화면에서 카드로 심은 아이디어 수
  async function draw(afterUse = false) {
    setError("");
    setQ(null);
    if (!afterUse) setNote("");
    try {
      setQ((await api.scamperCards(def.id, 1))[0]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "카드를 받지 못했어요");
    }
  }
  useEffect(() => {
    draw();
  }, [def.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const drawButton = (
    <button className="ghost wide draw-card" onClick={() => draw()}>
      🃏 다른 카드 뽑기
    </button>
  );
  const links = (
    <button className="link small" onClick={onBack}>
      아이디어 쓰기로{planted > 0 ? ` (카드로 ${planted}개 심음)` : ""}
    </button>
  );
  if (error)
    return (
      <Focus kicker="아이디어 만들기 · SCAMPER" title="카드를 받지 못했어요" sub={error} links={links}>
        {drawButton}
      </Focus>
    );
  if (!q) return <Loading text={note ? "다음 카드를 고르는 중…" : "카드를 고르는 중…"} />;
  const type = String(q.raw_output?.type ?? "");
  return (
    <Focus
      note={note || undefined}
      kicker={`아이디어 만들기 · SCAMPER · ${SCAMPER_KO[type] ?? type}`}
      title={q.question_text}
      sub={def.hmw_text}
      links={links}
    >
      <Answer
        key={q.id}
        placeholder="이 카드로 떠오른 아이디어"
        button="아이디어로 심기"
        onSubmit={async (t) => {
          await onUse(t, q.id);
          setPlanted((n) => n + 1);
          setNote("🌱 아이디어로 심었어요 · 다음 카드예요");
          await draw(true);
        }}
      />
      {drawButton}
    </Focus>
  );
}

/** 한 문장 카드: 처음 보는 사람도 이해할 한 문장. 초안은 막혔을 때만. */
function CardFocus({
  def,
  solutions,
  picked,
  onBack,
  onSaved,
}: {
  def: Definition;
  solutions: Solution[];
  picked: number | null;
  onBack: () => void;
  onSaved: (c: OneLineCard) => void;
}) {
  const [versions, setVersions] = useState<OneLineCard[] | null>(null);
  const [initial, setInitial] = useState("");
  const [draftId, setDraftId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const ids = picked ? [picked] : solutions.slice(0, 1).map((s) => s.id);

  useEffect(() => {
    api.cardVersions(def.id).then((vs) => {
      setVersions(vs);
      if (vs[0]) setInitial(vs[0].sentence);
    });
  }, [def.id]);

  if (!versions) return <Loading text="불러오는 중…" />;
  return (
    <Focus
      kicker="아이디어 확인하기 · 한 문장 카드"
      title="처음 보는 사람도 바로 이해할 한 문장으로 적어 보세요"
      sub={solutions.find((s) => s.id === ids[0])?.text}
      links={
        <>
          <button
            className="link small"
            onClick={async () => {
              setError("");
              try {
                const d = await api.cardDraft(def.id, ids);
                setInitial(d.sentence);
                setDraftId(d.draft_log_id);
              } catch (e) {
                setError(e instanceof ApiError ? e.message : "초안을 받지 못했어요");
              }
            }}
          >
            막혔어요 → 신선의 초안 보기
          </button>
          <button className="link small" onClick={onBack}>
            아이디어 쓰기로
          </button>
        </>
      }
    >
      {error && <p className="error">{error}</p>}
      <Answer
        key={initial}
        initial={initial}
        placeholder="한 문장"
        button={`저장하기 (v${(versions[0]?.version ?? 0) + 1})`}
        onSubmit={async (sentence) => {
          const c = await api.saveCard(def.id, {
            sentence,
            solution_ids: ids,
            style: { theme: "forest", emoji: "🌱" },
            draft_log_id: draftId,
          });
          setVersions((vs) => [c, ...(vs ?? [])]);
          onSaved(c);
        }}
      />
    </Focus>
  );
}

// ---------------- Deliver: NUF + 가정 ----------------

function Deliver({ solutions }: { solutions: Solution[] }) {
  const [scores, setScores] = useState<Record<number, Score>>({});
  const did = solutions[0]?.definition_id;

  useEffect(() => {
    if (!did) return;
    api.scores(did).then((ss) => setScores(Object.fromEntries(ss.map((s) => [s.solution_id, s]))));
  }, [did]);

  if (solutions.length === 0) return <p className="empty">먼저 아이디어를 적어 주세요.</p>;

  const sorted = [...solutions].sort((a, b) => (scores[b.id]?.total ?? -1) - (scores[a.id]?.total ?? -1));
  const update = (s: Score) => setScores((m) => ({ ...m, [s.solution_id]: s }));

  return (
    <div>
      <p className="muted small">
        아이디어마다 새로움(N)·유용함(U)·실현 가능성(F)을 1~5점으로 매겨요. 점수가 높은 것부터 위로 올라와요.
      </p>
      {sorted.map((s) => (
        <NufRow key={s.id} solution={s} score={scores[s.id]} onScore={update} />
      ))}
    </div>
  );
}

function NufRow({ solution, score, onScore }: { solution: Solution; score?: Score; onScore: (s: Score) => void }) {
  const [open, setOpen] = useState(false);
  const [newItem, setNewItem] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const items = score?.assumptions ?? [];

  async function set(k: "new" | "useful" | "feasible", v: number) {
    onScore(await api.setScore(solution.id, { [k]: v }));
  }
  async function saveItems(next: typeof items) {
    // 체크는 바로 보이게 먼저 반영하고, 서버 응답으로 맞춘다
    if (score) onScore({ ...score, assumptions: next });
    onScore(await api.setScore(solution.id, { assumptions: next }));
  }
  async function ai() {
    setLoading(true);
    setError("");
    try {
      onScore(await api.aiAssumptions(solution.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "가정을 받지 못했어요");
    } finally {
      setLoading(false);
    }
  }

  const checked = items.filter((a) => a.checked).length;

  return (
    <div className="nuf card">
      <div className="nuf-head">
        <p>{solution.text}</p>
        <strong className="total">{score?.total ?? "–"}</strong>
      </div>
      {(["new", "useful", "feasible"] as const).map((k) => (
        <div key={k} className="nuf-line">
          <span className="small">{{ new: "N 새로움", useful: "U 유용함", feasible: "F 실현 가능성" }[k]}</span>
          <Scale value={score?.[k] ?? null} onChange={(v) => set(k, v)} />
        </div>
      ))}
      <button className="link small" onClick={() => setOpen(!open)}>
        {open ? "가정 접기" : `가정 체크리스트 ${items.length ? `(${checked}/${items.length} 확인)` : ""}`}
      </button>
      {open && (
        <div className="assumptions">
          <p className="muted small">이 아이디어가 통하려면 참이어야 하는 것들이에요. 확인한 것에 체크해요.</p>
          {items.map((a, i) => (
            <label key={i} className="check">
              <input
                type="checkbox"
                checked={a.checked}
                onChange={() => saveItems(items.map((x, j) => (j === i ? { ...x, checked: !x.checked } : x)))}
              />
              <span>
                {a.text} {a.source === "ai" && <span className="muted small">🧙</span>}
              </span>
            </label>
          ))}
          <div className="row">
            <input placeholder="가정 직접 추가" value={newItem} onChange={(e) => setNewItem(e.target.value)} />
            <button
              className="ghost"
              disabled={!newItem.trim()}
              onClick={() => {
                saveItems([...items, { text: newItem.trim(), checked: false, source: "user" }]);
                setNewItem("");
              }}
            >
              추가
            </button>
          </div>
          {error && <p className="error">{error}</p>}
          <button className="ghost" disabled={loading} onClick={ai}>
            {loading ? "가정을 찾는 중…" : "신선에게 가정 받기"}
          </button>
        </div>
      )}
    </div>
  );
}

// ---------------- 정보 피드 (목업) ----------------

/** Develop에서 막혔을 때: 내 문제와 본질이 비슷한 사례 3개 */
function Similar({ def }: { def: Definition }) {
  const [found, setFound] = useState<{ item: FeedItem; similarity: number }[] | null>(null);
  const [loading, setLoading] = useState(false);
  async function load() {
    setLoading(true);
    try {
      setFound(await api.feedFor(def.id));
    } finally {
      setLoading(false);
    }
  }
  return (
    <div className="feed">
      <h3>비슷한 문제를 푼 사례</h3>
      {!found && (
        <>
          <p className="intro">막혔다면, 내 문제와 본질이 비슷한 다른 분야의 사례를 보고 힌트를 얻어 보세요.</p>
          <button className="ghost" disabled={loading} onClick={load}>
            {loading ? "사례를 찾는 중…" : "비슷한 사례 보기"}
          </button>
        </>
      )}
      {found?.length === 0 && <p className="muted small">아직 비슷한 사례가 없어요.</p>}
      {found?.map((f) => (
        <FeedCard key={f.item.id} item={f.item} context={{ type: "definition", id: def.id }} />
      ))}
    </div>
  );
}

const FEED_TAGS = ["생활", "교육", "이동", "식품", "금융", "의료", "주거", "물류", "업무", "환경"];

/** 사례 둘러보기 (분야별) */
function Browse() {
  const [tag, setTag] = useState<string | undefined>(undefined);
  const [items, setItems] = useState<FeedItem[]>([]);
  const [shown, setShown] = useState(5);
  useEffect(() => {
    api.feed(tag).then(setItems);
    setShown(5);
  }, [tag]);
  return (
    <div className="feed">
      <h3>사례 둘러보기</h3>
      <div className="pick">
        <button className={`pill ${!tag ? "on" : ""}`} onClick={() => setTag(undefined)}>
          전체
        </button>
        {FEED_TAGS.map((t) => (
          <button key={t} className={`pill ${tag === t ? "on" : ""}`} onClick={() => setTag(t)}>
            {t}
          </button>
        ))}
      </div>
      {items.slice(0, shown).map((i) => (
        <FeedCard key={i.id} item={i} context={{ type: "browse" }} />
      ))}
      {items.length > shown && (
        <button className="ghost" onClick={() => setShown(shown + 5)}>
          사례 더 보기
        </button>
      )}
    </div>
  );
}
