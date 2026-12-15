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

const TEST_FIELDS = [
  { key: "hypothesis", title: "이 해결책이 통하려면 무엇이 사실이어야 하나요?", placeholder: "확인할 가설 하나" },
  { key: "action", title: "이번 주에 누구에게, 어디서, 무엇을 해 볼까요?", placeholder: "앱 없이 사람이 흉내 내도 돼요" },
  { key: "success_criterion", title: "해 보기 전에, 성공 기준을 숫자로 정해요", placeholder: "예: 10명 중 5명 이상이 신청한다" },
] as const;
type TestDraft = { hypothesis: string; action: string; success_criterion: string; on_fail: FailStage | null };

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
  | { s: "card" };

const DEVELOP_SCREENS = ["write", "stuck", "scamper", "concrete", "borrowSimilar", "list"];

function DefinitionWork({ def, nav, onBack }: { def: Definition; nav: GrowNav; onBack: () => void }) {
  const [solutions, setSolutions] = useState<Solution[] | null>(null);
  const [tests, setTests] = useState<SolutionTest[]>([]);
  const [screen, setScreen] = useState<Screen | null>(null);
  const [note, setNote] = useState("");
  const [draft, setDraft] = useState<TestDraft>({ hypothesis: "", action: "", success_criterion: "", on_fail: null });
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
                setDraft({ hypothesis: "", action: "", success_criterion: "", on_fail: null });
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
      const f = TEST_FIELDS[screen.i];
      return (
        <Focus
          kicker={`전달 · 가장 작은 테스트 ${screen.i + 1}/5`}
          title={f.title}
          sub={sol(screen.sid)?.text}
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
              setScreen(screen.i < TEST_FIELDS.length - 1 ? { ...screen, i: screen.i + 1 } : { s: "onFail", sid: screen.sid });
            }}
          />
        </Focus>
      );
    }

    case "onFail":
      return (
        <Focus
          kicker="전달 · 가장 작은 테스트 4/5"
          title="기준에 못 미치면 어디로 돌아갈까요?"
          links={
            <button className="link small" onClick={() => setScreen({ s: "test", sid: screen.sid, i: 2 })}>
              이전
            </button>
          }
        >
          {FAIL_OPTIONS.map((o) => (
            <Choice
              key={o.key}
              hint={o.hint}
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
          kicker="전달 · 가장 작은 테스트 5/5"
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
          sub={today ? "해 보고 나서 결과를 적어 주세요." : `${due.toLocaleDateString("ko-KR")}에 결과를 물어볼게요.`}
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
      if (screen.i < 2)
        return (
          <Focus
            kicker={`전달 · 테스트 결과 ${screen.i + 1}/3`}
            title={screen.i === 0 ? "해 보니 어땠나요?" : "무엇을 배웠나요?"}
            sub={screen.i === 0 ? `${t.action} · 기준: ${t.success_criterion}` : `결과: ${t.result}`}
            links={
              <>
                <button className="link small" onClick={() => setScreen({ s: "write" })}>
                  나중에 적을게요
                </button>
              </>
            }
          >
            <Answer
              key={screen.i}
              initial={(screen.i === 0 ? t.result : t.learned) ?? ""}
              placeholder={screen.i === 0 ? "결과 (숫자 그대로)" : "배운 것"}
              button="다음"
              onSubmit={async (text) => {
                const nt = await api.editTest(t.id, screen.i === 0 ? { result: text } : { learned: text });
                replaceTest(nt);
                setScreen({ s: "result", t: nt, i: screen.i + 1 });
              }}
            />
          </Focus>
        );
      return (
        <Focus kicker="전달 · 테스트 결과 3/3" title="이 해결책을 어떻게 할까요?" sub={`기준: ${t.success_criterion} · 결과: ${t.result}`}>
          {DECISIONS.map((d) => (
            <Choice
              key={d.key}
              hint={d.hint}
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
      return <CardFocus def={def} solutions={solutions} picked={picked} onBack={() => setScreen({ s: "write" })} />;
  }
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
}: {
  def: Definition;
  solutions: Solution[];
  picked: number | null;
  onBack: () => void;
}) {
  const [versions, setVersions] = useState<OneLineCard[] | null>(null);
  const [initial, setInitial] = useState("");
  const [draftId, setDraftId] = useState<number | null>(null);
  const [saved, setSaved] = useState<OneLineCard | null>(null);
  const [error, setError] = useState("");
  const ids = picked ? [picked] : solutions.slice(0, 1).map((s) => s.id);

  useEffect(() => {
    api.cardVersions(def.id).then((vs) => {
      setVersions(vs);
      if (vs[0]) setInitial(vs[0].sentence);
    });
  }, [def.id]);

  if (!versions) return <Loading text="불러오는 중…" />;
  if (saved)
    return (
      <Focus kicker="전달 · 한 문장 카드" title="🌳 정원에 심었어요" links={<button className="link small" onClick={onBack}>해결책 쓰기로</button>}>
        <OneLine sentence={saved.sentence} style={saved.style} />
        <button className="ghost" onClick={() => setSaved(null)}>
          다시 다듬기
        </button>
      </Focus>
    );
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
          setSaved(c);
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
