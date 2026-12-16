import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import Scale from "../components/Scale";
import OneLine from "../components/OneLine";
import FeedCard from "../components/FeedCard";
import { Answer, Choice, Focus, Loading, StuckScreen } from "../components/Focus";
import { looksStuck } from "../components/StuckHelp";
import type { Definition, FailStage, FeedItem, OneLineCard, Question, Score, Solution, SolutionTest } from "../types";
import { SCAMPER_KO } from "../types";
import { DELIVER_TOOLS, DEVELOP_TOOLS } from "../stuck";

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
  const [open, setOpen] = useState<Definition | null>(null);

  function reload() {
    api.definitions(ideaId).then(setDefs);
  }
  useEffect(reload, [ideaId]);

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
      <h3>정의한 문제</h3>
      {defs.length === 0 && (
        <p className="empty">정의 단계에서 묶음을 들여다보고 문제 정의를 저장하면 여기에 나타나요.</p>
      )}
      {defs.map((d) => (
        <button key={d.id} className="def-item" onClick={() => setOpen(d)}>
          <span className="small muted">
            {d.who}는 {d.need}이 필요하다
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

/** 구체화 카드 (고정 질문, AI 없음): 막연한 말을 실제 이름으로, 어려운 가정을 없애 줄 파트너, 전달 경로 */
const CONCRETE: { type: string; title: string; q: string }[] = [
  {
    type: "concrete_name",
    title: "실제 이름으로",
    q: "해결책 속 막연한 말(장소, 가게, 사람, 물건)을 실제 이름으로 바꾸면 어떻게 되나요?",
  },
  {
    type: "concrete_partner",
    title: "손잡을 곳",
    q: "이 해결책에서 가장 어려운 부분을 이미 해결하고 있는 회사나 사람은 누구인가요? 그곳과 손잡으면 어떻게 달라지나요?",
  },
  {
    type: "concrete_channel",
    title: "전달 경로",
    q: "이 해결책은 사용자 손에 어떻게 전달되나요? 어디서 처음 만나고, 무엇을 받게 되나요?",
  },
];

const FAIL_OPTIONS: { key: FailStage; label: string; hint: string }[] = [
  { key: "develop", label: "발전으로", hint: "다른 해결책을 테스트해요" },
  { key: "define", label: "정의로", hint: "문제 정의나 HMW를 다시 봐요" },
  { key: "discover", label: "발견으로", hint: "사람과 상황을 더 알아봐요" },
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
  { key: "drop", label: "버리기", hint: "이 해결책은 내려놓아요" },
] as const;
const DECISION_KO = { keep: "유지", modify: "수정", drop: "버리기" } as const;

type TestDraft = { hypothesis: string; audience: string; action: string; success_criterion: string; on_fail: FailStage | null };
const EMPTY_DRAFT: TestDraft = { hypothesis: "", audience: "", action: "", success_criterion: "", on_fail: null };
type TestField = { key: Exclude<keyof TestDraft, "on_fail">; title: string; sub?: string; placeholder: string };

/** 전달 질문: 가설 → 누구에게 몇 명 → 무엇을 보여 줄지 → 성공 기준. 앞에서 쓴 말을 다음 질문에 이어 붙인다. */
function testFields(def: Definition, d: TestDraft): TestField[] {
  return [
    {
      key: "hypothesis",
      title: "이 해결책이 통하려면 무엇이 사실이어야 하나요?",
      sub: "이게 틀리면 해결책 전체가 무너지는 것 하나만요.",
      placeholder: `예: ${def.who}가 …하면 …한다`,
    },
    {
      key: "audience",
      title: "누구에게 보여 줄까요? 몇 명인가요?",
      sub: `정의한 사람: ${def.who}`,
      placeholder: `예: 주변의 ${def.who} 5명`,
    },
    {
      key: "action",
      title: "앱 없이, 무엇을 보여 주거나 대신 해 줄까요?",
      sub: d.audience ? `보여 줄 사람: ${d.audience}` : undefined,
      placeholder: "예: 종이에 그린 화면 보여 주기, 직접 추천해 주기, 신청 글 하나 올리기",
    },
    {
      key: "success_criterion",
      title: "해 보기 전에 정해요. 몇 명이 무엇을 하면 성공인가요?",
      sub: "말보다 행동(신청, 클릭, 다시 찾아옴)을 세면 더 믿을 만해요.",
      placeholder: d.audience ? `예: ${d.audience} 중 _명 이상이 …한다` : "예: 10명 중 5명 이상이 신청한다",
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

type Screen =
  | { s: "write" }
  | { s: "stuck" }
  | { s: "scamper" }
  | { s: "concrete"; i: number }
  | { s: "borrowSimilar" }
  | { s: "list" }
  | { s: "pick" }
  | { s: "nuf" }
  | { s: "test"; sid: number; i: number }
  | { s: "onFail"; sid: number }
  | { s: "days"; sid: number }
  | { s: "partner"; t: SolutionTest }
  | { s: "planned"; t: SolutionTest }
  | { s: "result"; t: SolutionTest; i: number }
  | { s: "decided"; t: SolutionTest }
  | { s: "deliverStuck"; back: Screen }
  | { s: "card" }
  | { s: "after"; card: OneLineCard }
  | { s: "story"; card: OneLineCard | null };

const DEVELOP_SCREENS = ["write", "stuck", "scamper", "concrete", "borrowSimilar", "list"];

function DefinitionWork({ def, nav, onBack }: { def: Definition; nav: GrowNav; onBack: () => void }) {
  const [solutions, setSolutions] = useState<Solution[] | null>(null);
  const [tests, setTests] = useState<SolutionTest[]>([]);
  const [screen, setScreen] = useState<Screen | null>(null);
  const [note, setNote] = useState("");
  const [draft, setDraft] = useState<TestDraft>(EMPTY_DRAFT);
  const [picked, setPicked] = useState<number | null>(null);

  // 처음 열 때: 결과를 적을 테스트가 있으면 그것부터, 아니면 해결책 쓰기
  useEffect(() => {
    api.solutions(def.id).then(async (ss) => {
      setSolutions(ss);
      const ts = (await Promise.all(ss.map((x) => api.tests(x.id)))).flat();
      setTests(ts);
      const due = ts.find((t) => !t.decision && new Date(t.due_at).getTime() <= Date.now());
      setScreen(due ? { s: "result", t: due, i: 0 } : { s: "write" });
    });
  }, [def.id]);

  useEffect(() => {
    if (screen) nav.onStep(DEVELOP_SCREENS.includes(screen.s) ? "develop" : "deliver");
  }, [screen?.s]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!solutions || !screen) return <Loading text="불러오는 중…" />;

  const sol = (id: number) => solutions.find((x) => x.id === id);
  async function add(text: string, qid?: number, type?: string) {
    const s = await api.addSolution(def.id, text, qid, type);
    setSolutions((ss) => [...(ss ?? []), s]);
    setNote(`🌱 해결책을 심었어요 (${solutions!.length + 1}개)`);
  }
  const replaceTest = (t: SolutionTest) => setTests((ts) => (ts.some((x) => x.id === t.id) ? ts.map((x) => (x.id === t.id ? t : x)) : [...ts, t]));
  const backToList = (
    <button className="link small" onClick={onBack}>
      ← 정의한 문제 목록
    </button>
  );
  const toWrite = (
    <button className="link small" onClick={() => setScreen({ s: "write" })}>
      해결책 쓰기로
    </button>
  );
  const open = tests.filter((t) => !t.decision);

  /** "어디로 돌아갈까요?" 선택지마다, 그 단계에서 내가 썼던 말을 그대로 보여 준다. */
  function failHint(key: FailStage, sid?: number): string {
    if (key === "define") return `HMW: ${def.hmw_text}`;
    if (key === "discover") return `${def.who}의 상황을 더 알아봐요 · 막고 있던 것: ${def.insight}`;
    const others = solutions!.filter((x) => x.id !== sid);
    if (!others.length) return "새 해결책을 더 떠올려요";
    return `다른 해결책: ${others[0].text}${others.length > 1 ? ` 외 ${others.length - 1}개` : ""}`;
  }

  switch (screen.s) {
    case "write":
      return (
        <Focus
          note={note}
          kicker={`발전 · 해결책 ${solutions.length}개`}
          title={def.hmw_text}
          links={
            <>
              <button className="link small" onClick={() => setScreen({ s: "stuck" })}>
                막혔어요
              </button>
              {solutions.length > 0 && (
                <button className="link small" onClick={() => setScreen({ s: "list" })}>
                  심은 해결책 {solutions.length}개
                </button>
              )}
              {solutions.length > 0 && (
                <button className="link small" onClick={() => setScreen({ s: "pick" })}>
                  충분해요 → 테스트할 것 고르기
                </button>
              )}
              {open.length > 0 && (
                <button className="link small" onClick={() => setScreen({ s: "result", t: open[0], i: 0 })}>
                  테스트 결과 적기 ({open.length})
                </button>
              )}
              {tests.length > 0 && (
                <button className="link small" onClick={() => setScreen({ s: "story", card: null })}>
                  지금까지의 이야기
                </button>
              )}
              {backToList}
            </>
          }
        >
          <Answer
            placeholder="해결책 하나 (엉뚱해도, 앱이 아니어도 괜찮아요)"
            button="심기"
            onSubmit={(t) => (looksStuck(t) ? setScreen({ s: "stuck" }) : add(t))}
          />
        </Focus>
      );

    case "stuck":
      return (
        <StuckScreen
          kicker="발전 · 막혔을 때"
          onClose={() => setScreen({ s: "write" })}
          tools={[
            ...DEVELOP_TOOLS(() => setScreen({ s: "scamper" })).map((t) =>
              t.key === "concrete" ? { ...t, body: undefined, onPick: () => setScreen({ s: "concrete", i: 0 }) } : t,
            ),
            { key: "similar", label: "힌트가 필요해요 → 비슷한 문제를 푼 사례", onPick: () => setScreen({ s: "borrowSimilar" }) },
          ]}
        />
      );

    case "scamper":
      return <ScamperFocus def={def} onUse={(t, qid) => add(t, qid)} onBack={() => setScreen({ s: "write" })} />;

    case "concrete": {
      const c = CONCRETE[screen.i];
      return (
        <Focus
          note={note}
          kicker={`발전 · 구체화 ${screen.i + 1}/${CONCRETE.length} · ${c.title}`}
          title={c.q}
          sub="떠올린 해결책 하나를 이 질문으로 다듬어 보세요."
          links={
            <>
              {screen.i < CONCRETE.length - 1 && (
                <button className="link small" onClick={() => setScreen({ s: "concrete", i: screen.i + 1 })}>
                  다음 카드
                </button>
              )}
              {toWrite}
            </>
          }
        >
          <Answer key={c.type} placeholder="다듬은 해결책" button="해결책으로 심기" onSubmit={(t) => add(t, undefined, c.type)} />
        </Focus>
      );
    }

    case "borrowSimilar":
      return (
        <Focus kicker="발전 · 비슷한 사례" title="비슷한 문제를 다른 분야는 어떻게 풀었을까요?" links={toWrite}>
          <Similar def={def} />
        </Focus>
      );

    case "list":
      return (
        <Focus kicker="발전" title={`심은 해결책 ${solutions.length}개`} links={toWrite}>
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
          kicker="전달 · 고르기"
          title="먼저 테스트해 볼 해결책 하나를 고르세요"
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
              onClick={() => {
                setPicked(s.id);
                setDraft(EMPTY_DRAFT);
                setScreen({ s: "test", sid: s.id, i: 0 });
              }}
            >
              {s.text}
            </Choice>
          ))}
        </Focus>
      );

    case "nuf":
      return (
        <Focus
          kicker="전달 · 점수로 비교하기"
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
      return <StuckScreen kicker="전달 · 막혔을 때" tools={DELIVER_TOOLS} onClose={() => setScreen(screen.back)} />;

    case "test": {
      const fields = testFields(def, draft);
      const f = fields[screen.i];
      return (
        <Focus
          kicker={`전달 · 가장 작은 테스트 ${screen.i + 1}/${TEST_STEPS}`}
          title={f.title}
          sub={
            <>
              <span className="muted">해결책: {sol(screen.sid)?.text}</span>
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
                다른 해결책 고르기
              </button>
            </>
          }
        >
          <Answer
            key={f.key}
            initial={draft[f.key]}
            placeholder={f.placeholder}
            button="다음"
            onSubmit={(t) => {
              if (looksStuck(t)) return setScreen({ s: "deliverStuck", back: screen });
              setDraft((d) => ({ ...d, [f.key]: t }));
              setScreen(screen.i < fields.length - 1 ? { ...screen, i: screen.i + 1 } : { s: "onFail", sid: screen.sid });
            }}
          />
        </Focus>
      );
    }

    case "onFail":
      return (
        <Focus
          kicker={`전달 · 가장 작은 테스트 5/${TEST_STEPS}`}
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
          kicker={`전달 · 가장 작은 테스트 ${TEST_STEPS}/${TEST_STEPS}`}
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
                setScreen({ s: "partner", t });
              }}
            >
              {d.label}
            </Choice>
          ))}
        </Focus>
      );

    case "partner":
      return (
        <Focus
          kicker="전달 · 테스트를 정했어요"
          title="이 가설을 확인하기 어렵다면, 누구와 손잡으면 쉬워질까요?"
          sub={`가설: ${screen.t.hypothesis}`}
          links={
            <button className="link small" onClick={() => setScreen({ s: "planned", t: screen.t })}>
              안 떠올라요, 넘어가기
            </button>
          }
        >
          <Answer
            placeholder="떠오른 해결책"
            button="새 해결책으로 심기"
            onSubmit={async (t) => {
              await add(t, undefined, "concrete_partner");
              setScreen({ s: "planned", t: screen.t });
            }}
          />
        </Focus>
      );

    case "planned": {
      const due = new Date(screen.t.due_at);
      const today = due.getTime() <= Date.now();
      return (
        <Focus
          note={note}
          kicker="전달 · 테스트 계획"
          title={screen.t.action}
          sub={
            <>
              {screen.t.audience && <>누구에게: {screen.t.audience} · </>}성공 기준: {screen.t.success_criterion}
              <br />
              {today ? "해 보고 나서 결과를 적어 주세요." : `${due.toLocaleDateString("ko-KR")}에 결과를 물어볼게요.`}
            </>
          }
          links={
            <>
              <button className="link small" onClick={() => setScreen({ s: "pick" })}>
                다른 해결책도 테스트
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
      const kicker = `전달 · 테스트 결과 ${screen.i + 1}/5`;
      const saveText = (field: "result" | "quote" | "learned") => async (text: string) => {
        const nt = await api.editTest(t.id, { [field]: text });
        replaceTest(nt);
        setScreen({ s: "result", t: nt, i: screen.i + 1 });
      };
      if (screen.i === 0)
        return (
          <Focus
            kicker={kicker}
            title={t.audience ? `${t.audience}에게 해 보니, 몇 명이 어떻게 했나요?` : "해 보니, 몇 명이 어떻게 했나요?"}
            sub={`한 일: ${t.action} · 기준: ${t.success_criterion}`}
            links={later}
          >
            <Answer key="result" initial={t.result ?? ""} placeholder="숫자 그대로 (예: 5명 중 2명이 신청)" button="다음" onSubmit={saveText("result")} />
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
            title="가장 기억에 남는 반응이나 말 한마디는요?"
            sub="들은 말 그대로, 표정이나 행동도 좋아요."
            links={
              <>
                <button className="link small" onClick={() => setScreen({ s: "result", t, i: 3 })}>
                  딱히 없어요
                </button>
                {prevBtn}
              </>
            }
          >
            <Answer key="quote" initial={t.quote ?? ""} placeholder="예: “가격부터 보여 주면 좋겠어요”" button="다음" onSubmit={saveText("quote")} />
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
          title="이 해결책을 어떻게 할까요?"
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
          kicker={`전달 · ${DECISION_KO[t.decision!]}`}
          title={keep ? "이 해결책을 한 문장 카드로 남겨 볼까요?" : `정해 둔 대로 ${FAIL_KO[failTo]} 돌아가 볼까요?`}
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

    case "after": {
      // 카드 이후: 카드를 사람들에게 보여 주기 / 더 크게 테스트 / 지금까지의 이야기 모으기
      const card = screen.card;
      const sid = card.solution_ids[0] ?? picked;
      const last = [...tests].reverse().find((t) => t.solution_id === sid && t.decision);
      return (
        <Focus
          kicker="전달 · 카드 다음"
          title="🌳 정원에 심었어요. 다음 한 걸음은요?"
          links={
            <>
              <button className="link small" onClick={() => setScreen({ s: "card" })}>
                카드 다시 다듬기
              </button>
              {backToList}
            </>
          }
        >
          <OneLine sentence={card.sentence} style={card.style} />
          {sid != null && (
            <Choice
              hint="카드만 보고 무엇인지 알아듣는지, 써 보고 싶어 하는지 봐요"
              onClick={() => {
                setPicked(sid);
                setDraft({
                  ...EMPTY_DRAFT,
                  hypothesis: "처음 보는 사람도 이 카드만 보고 무엇인지 알아듣고, 써 보고 싶어 한다",
                  action: `한 문장 카드 보여 주기: ${card.sentence}`,
                });
                setScreen({ s: "test", sid, i: 1 });
              }}
            >
              처음 보는 사람에게 카드 보여 주기
            </Choice>
          )}
          {sid != null && (
            <Choice
              hint={last ? `지난번: ${last.audience ? last.audience + " · " : ""}${last.result ?? ""}` : "더 많은 사람, 더 진짜에 가깝게"}
              onClick={() => {
                setPicked(sid);
                setDraft({ ...EMPTY_DRAFT, hypothesis: last?.hypothesis ?? "" });
                setScreen({ s: "test", sid, i: 0 });
              }}
            >
              더 크게 테스트하기
            </Choice>
          )}
          <Choice hint="사업계획서에 옮길 수 있게, 내가 쓴 말 그대로" onClick={() => setScreen({ s: "story", card })}>
            지금까지의 이야기 모아 보기
          </Choice>
        </Focus>
      );
    }

    case "story":
      return (
        <Story
          def={def}
          solutions={solutions}
          tests={tests}
          card={screen.card}
          links={
            <>
              {screen.card && (
                <button className="link small" onClick={() => setScreen({ s: "after", card: screen.card! })}>
                  다음 한 걸음으로
                </button>
              )}
              {backToList}
            </>
          }
        />
      );
  }
}

/** 지금까지의 이야기: 문제 정의 → 해결책 → 테스트 → 한 문장 카드. 사용자가 쓴 말만, 고치지 않고 모은다. */
function Story({
  def,
  solutions,
  tests,
  card,
  links,
}: {
  def: Definition;
  solutions: Solution[];
  tests: SolutionTest[];
  card: OneLineCard | null;
  links: React.ReactNode;
}) {
  const [copied, setCopied] = useState(false);
  const chosen = card ? solutions.filter((s) => card.solution_ids.includes(s.id)) : [];
  const shown = chosen.length ? chosen : solutions;
  const testsOf = (sid: number) => tests.filter((t) => t.solution_id === sid);
  const lines: string[] = [
    "[문제]",
    `누구: ${def.who}`,
    `원하는 것: ${def.need}`,
    `막고 있는 것: ${def.insight}`,
    `HMW: ${def.hmw_text}`,
    "",
    "[해결책과 테스트]",
    ...shown.flatMap((s) => [
      `- ${s.text}`,
      ...testsOf(s.id).flatMap((t, i) => [
        `  테스트 ${i + 1}. 가설: ${t.hypothesis}`,
        `    ${t.audience ? `누구에게: ${t.audience} / ` : ""}한 일: ${t.action}`,
        `    성공 기준: ${t.success_criterion}`,
        ...(t.result ? [`    결과: ${t.result}${t.met ? ` (${MET_KO[t.met]})` : ""}`] : []),
        ...(t.quote ? [`    들은 말: ${t.quote}`] : []),
        ...(t.learned ? [`    배운 것: ${t.learned}`] : []),
        ...(t.decision ? [`    판단: ${DECISION_KO[t.decision]}`] : []),
      ]),
    ]),
    ...(card ? ["", "[한 문장]", card.sentence] : []),
  ];
  return (
    <Focus kicker="전달 · 지금까지의 이야기" title="내가 쓴 말 그대로 모았어요" sub="사업계획서의 문제 · 해결책 · 검증 칸에 옮겨 쓸 수 있어요." links={links}>
      <pre className="story">{lines.join("\n")}</pre>
      <button
        className="primary wide"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(lines.join("\n"));
            setCopied(true);
          } catch {
            setCopied(false);
          }
        }}
      >
        {copied ? "복사했어요" : "글로 복사하기"}
      </button>
    </Focus>
  );
}

/** SCAMPER 카드 한 장 */
function ScamperFocus({ def, onUse, onBack }: { def: Definition; onUse: (t: string, qid: number) => Promise<void>; onBack: () => void }) {
  const [q, setQ] = useState<Question | null>(null);
  const [error, setError] = useState("");
  const [used, setUsed] = useState(false);
  async function draw() {
    setError("");
    setQ(null);
    setUsed(false);
    try {
      setQ((await api.scamperCards(def.id, 1))[0]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "카드를 받지 못했어요");
    }
  }
  useEffect(() => {
    draw();
  }, [def.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const links = (
    <>
      <button className="link small" onClick={draw}>
        다른 카드 뽑기
      </button>
      <button className="link small" onClick={onBack}>
        해결책 쓰기로
      </button>
    </>
  );
  if (error) return <Focus kicker="발전 · SCAMPER" title="카드를 받지 못했어요" sub={error} links={links} />;
  if (!q) return <Loading text="카드를 고르는 중…" />;
  const type = String(q.raw_output?.type ?? "");
  return (
    <Focus
      note={used ? "🌱 해결책으로 심었어요" : undefined}
      kicker={`발전 · SCAMPER · ${SCAMPER_KO[type] ?? type}`}
      title={q.question_text}
      sub={def.hmw_text}
      links={links}
    >
      <Answer
        key={q.id}
        placeholder="이 카드로 떠오른 해결책"
        button="해결책으로 심기"
        onSubmit={async (t) => {
          await onUse(t, q.id);
          setUsed(true);
        }}
      />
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
      kicker="전달 · 한 문장 카드"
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
            해결책 쓰기로
          </button>
        </>
      }
    >
      {error && <p className="error">{error}</p>}
      <Answer
        key={initial}
        initial={initial}
        placeholder="한 문장"
        button={`카드 심기 (v${(versions[0]?.version ?? 0) + 1})`}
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

  if (solutions.length === 0) return <p className="empty">먼저 해결책을 적어 주세요.</p>;

  const sorted = [...solutions].sort((a, b) => (scores[b.id]?.total ?? -1) - (scores[a.id]?.total ?? -1));
  const update = (s: Score) => setScores((m) => ({ ...m, [s.solution_id]: s }));

  return (
    <div>
      <p className="muted small">
        해결책마다 새로움(N)·유용함(U)·실현 가능성(F)을 1~5점으로 매겨요. 점수가 높은 것부터 위로 올라와요.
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
          <p className="muted small">이 해결책이 통하려면 참이어야 하는 것들이에요. 확인한 것에 체크해요.</p>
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
