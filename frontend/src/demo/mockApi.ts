/**
 * 데모 모드(VITE_DEMO=1): 서버 없이 브라우저 안에서 백엔드 API를 흉내 낸다.
 * - AI 대신 프롬프트 파일의 고정 질문·간단한 규칙으로 답한다 (백엔드의 LLM_MODE=fake와 같은 역할).
 * - 임베딩은 글자 2-gram 해시 (백엔드 FakeEmbedder와 같은 방식).
 * - 기록은 이 브라우저의 localStorage에만 남는다 (없으면 메모리).
 * 실제 앱 코드는 건드리지 않고 api.ts의 req만 이 함수로 바꿔 끼운다.
 */
import feedCsv from "../../../data/feed_seed/mock_cases.csv?raw";

type Json = any; // eslint-disable-line @typescript-eslint/no-explicit-any

class DemoError extends Error {
  constructor(public status: number, public detail: Json) {
    super(typeof detail === "string" ? detail : detail?.message ?? "오류");
  }
}

const KEY = "idea-garden-demo-v2"; // v2: 기록 하나를 골라 키우는 구조
const now = () => new Date().toISOString();

interface DB {
  seq: number;
  users: Json[];
  ideas: Json[];
  cards: Json[];
  clusters: Json[];
  questions: Json[];
  evals: Json[];
  defs: Json[];
  solutions: Json[];
  scores: Record<number, Json>;
  oneLine: Json[];
  feed: Json[];
  reactions: Json[];
  missions: Json[];
  tests: Json[];
  rewards: Json[];
  maps: Json[];
  /** 체험판: "30개 더 쓰기"로 늘린 오늘 한도 { 날짜: 늘린 개수 } */
  extraLimit?: Record<string, number>;
}

function fresh(): DB {
  return { seq: 1, users: [], ideas: [], cards: [], clusters: [], questions: [], evals: [], defs: [], solutions: [], scores: {}, oneLine: [], feed: [], reactions: [], missions: [], tests: [], rewards: [], maps: [] };
}

let mem: DB | null = null;
function load(): DB {
  if (mem) return mem;
  try {
    const raw = localStorage.getItem(KEY);
    mem = raw ? (JSON.parse(raw) as DB) : fresh();
  } catch {
    mem = fresh();
  }
  mem.missions ??= []; // 이전 버전에서 저장한 기록에도 새 칸을 붙인다
  mem.tests ??= [];
  mem.rewards ??= [];
  mem.maps ??= [];
  if (!mem.feed.length) seedFeed(mem);
  return mem;
}
function save() {
  try {
    localStorage.setItem(KEY, JSON.stringify(mem));
  } catch {
    /* 저장이 안 되면 메모리로만 */
  }
}
const id = (db: DB) => db.seq++;

// ---------------- 임베딩 (FakeEmbedder와 같은 방식) ----------------
function hash(s: string) {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
}
function embed(t: string): number[] {
  const v = new Array(384).fill(0);
  const s = t.replace(/\s/g, "");
  for (let i = 0; i < Math.max(s.length - 1, 1); i++) v[hash(s.slice(i, i + 2)) % 384] += 1;
  const n = Math.hypot(...v);
  return n ? v.map((x) => x / n) : v;
}
function cos(a: number[], b: number[]) {
  let d = 0, na = 0, nb = 0;
  for (let i = 0; i < a.length; i++) {
    d += a[i] * b[i];
    na += a[i] * a[i];
    nb += b[i] * b[i];
  }
  return na && nb ? d / Math.sqrt(na * nb) : 0;
}
function centroid(vs: number[][]) {
  return vs[0].map((_, i) => vs.reduce((s, v) => s + v[i], 0) / vs.length);
}

// ---------------- 피드 목업 ----------------
function parseCsv(text: string): string[][] {
  return text
    .trim()
    .split(/\r?\n/)
    .map((l) => l.split(","));
}
function seedFeed(db: DB) {
  const [head, ...rows] = parseCsv(feedCsv);
  for (const r of rows) {
    const o = Object.fromEntries(head.map((h, i) => [h, (r[i] ?? "").trim()]));
    if (!o.title) continue;
    db.feed.push({
      id: id(db),
      title: o.title,
      problem: o.problem,
      solution: o.solution,
      tags: o.tags.split(";").filter(Boolean),
      source_url: o.source_url || null,
      is_mock: true,
      embedding: embed(o.problem),
    });
  }
}

// ---------------- 고정 질문 (backend/prompts/*.yaml 과 같은 문구) ----------------
const FIXED: Record<string, string[]> = {
  // 발견 단계 갈래별 질문 (backend/prompts/discover.yaml 의 fixed_map 과 같게)
  "discover:assumption": ["친구가 \"그거 진짜 불편해?\" 하고 물으면 뭐라고 답할 것 같아요?", "이 주제에서 '당연히 그렇다'고 믿고 있는 것 하나는 무엇인가요?", "이게 정말 문제라고 생각하게 된 근거는 무엇인가요?", "같은 상황을 전혀 불편해하지 않는 사람이 있다면 왜일까요?"],
  "discover:who": ["이 불편함을 나 말고 또 누가 겪고 있을까요?", "이 상황에서 가장 크게 손해 보는 사람은 누구인가요?", "이 불편함과 얽혀 있는 사람이나 기관을 떠올려 볼래요?", "이 불편함을 만드는 쪽에 있는 사람은 누구일까요?"],
  "discover:context": ["하루 중 이 불편함을 경험하는 순간은 언제인가요?", "그 장면 바로 앞과 바로 뒤에는 무슨 일이 있나요?", "이 불편함이 가장 심해지는 장소나 조건은 어디인가요?", "마지막으로 이 불편을 겪은 날을 처음부터 따라가 볼래요?"],
  "discover:workaround": ["지금은 이 불편함을 어떻게 넘기고 있나요?", "이걸 버티느라 쓰는 시간이나 돈은 얼마나 되나요?", "이 문제를 덜어 주려는 서비스나 방법을 써 본 적 있나요?", "그 방법들이 여전히 아쉬운 점은 무엇인가요?"],
  "discover:verify": ["이 불편함이 진짜 있는지 밖에서 확인하려면, 누구에게 묻거나 어디를 찾아보면 될까요?", "누군가에게 물어본다면, 가장 먼저 묻고 싶은 것은 무엇인가요?", "직접 가서 지켜보면 좋을 장소와 시간은 언제인가요?", "지금 짐작 중에 가장 먼저 확인해 봐야 할 것은 무엇인가요?"],
  concrete: [
    "이 불편함을 마지막으로 겪은 건 언제였나요?",
    "그때 어디에서, 무엇을 하던 중이었나요?",
    "그 순간 옆에 누가 있었나요?",
    "그 상황에서 결국 어떻게 넘어갔나요?",
    "이 불편함이 하루 중 가장 자주 생기는 때는 언제인가요?",
    "같은 불편함을 겪는 다른 사람을 본 적이 있나요?",
    "그때 가장 짜증 났던 한 장면을 묘사해 줄래요?",
    "이 불편함 때문에 시간이나 돈을 얼마나 쓰게 되나요?",
    "지금은 이 불편함을 어떤 방법으로 버티고 있나요?",
    "이 불편함이 사라진다면 그날 하루는 어떻게 달라질까요?",
  ],
  revert: ["이 아이디어를 떠올린 순간, 무엇이 불편했나요?", "이게 없어서 곤란했던 장면이 있었나요?", "이 아이디어가 해결하려는 불편함을 한 문장으로 적어 볼래요?"],
  "5whys": [
    "이 일이 특히 불편하게 느껴지는 건 왜일까요?",
    "방금 적은 일은 무엇 때문에 생기는 걸까요?",
    "그 일이 한 번으로 끝나지 않고 자꾸 생기는 건 왜일까요?",
    "다들 알면서도 그 방식을 바꾸지 않는 건 왜일까요?",
    "결국 사람들이 이 일에서 진짜 바라는 건 뭘까요?",
  ],
  // "다른 쪽에서 보기" (backend/prompts/fivewhys.yaml fixed_map.other_angle)
  "5whys:other": [
    "이 일을 옆에서 지켜보는 사람은 왜 그렇다고 말할까요?",
    "이 불편함이 없었던 날은 무엇이 달랐나요?",
    "처음 이 일을 겪었을 때는 무엇 때문이었나요?",
    "이 일로 이득을 보는 쪽이 있다면 누구일까요?",
  ],
  paradox: [
    "이 불편함이 그렇게 싫은데도 계속 그 방식을 쓰게 되는 이유는 무엇일까요?",
    "이 묶음 안에서 서로 반대되는 바람이 있다면 무엇일까요?",
    "이 불편함이 사라지면 오히려 잃게 되는 것은 없을까요?",
  ],
  link: [
    "이 묶음들을 겪는 사람이 같은 사람이라면, 그 사람은 하루를 어떻게 보내고 있을까요?",
    "두 묶음의 불편함이 같은 순간에 함께 일어난 적이 있나요?",
    "한 묶음이 해결되면 다른 묶음에는 어떤 일이 생길까요?",
  ],
};
// 갈래별 첫 질문: 이 중 하나를 무작위로 (backend/prompts/discover.yaml 의 openers 와 같게)
const OPENERS: Record<string, string[]> = {
  assumption: [
    "이 아이디어가 떠오른 순간, 무슨 일이 있었어요?",
    "이 불편함, 왜 생기는 것 같아요? 짐작이라도 괜찮아요.",
    "이게 잘 될 것 같다고 느낀 이유를 한 줄로 적어 볼래요?",
  ],
  verify: ["이 불편함이 진짜 있는지 밖에서 확인하려면, 누구에게 묻거나 어디를 찾아보면 될까요?"],
};
const SCAMPER: Record<string, string> = {
  substitute: "지금 떠올린 방법에서 사람, 장소, 도구 중 하나를 바꾼다면 무엇으로 바꿀 수 있을까요?",
  combine: "이 문제와 전혀 상관없어 보이는 일상의 습관 하나를 붙인다면 무엇이 될까요?",
  adapt: "다른 분야에서 비슷한 문제를 이미 잘 풀고 있는 곳이 있다면 어디일까요?",
  modify: "지금 방법을 열 배 크게, 혹은 아주 작게 만든다면 어떻게 달라질까요?",
  put_to_other_use: "이미 가지고 있지만 다른 용도로 쓰이는 것 중 이 문제에 쓸 수 있는 건 무엇일까요?",
  eliminate: "이 상황에서 한 단계를 아예 없앤다면 어떤 단계를 없애고 싶나요?",
  reverse: "순서를 거꾸로 하거나, 주는 쪽과 받는 쪽을 바꾸면 어떻게 될까요?",
};
const WIDEN: Record<string, string> = {
  no_money: "돈이 하나도 없다면, 이 문제를 어떻게 풀 수 있을까요?",
  by_hand: "앱 없이 사람 한 명이 직접 해 준다면 무엇을 해 줄까요?",
  worse: "이 문제를 일부러 더 심하게 만들려면 어떻게 하면 될까요? 그걸 거꾸로 뒤집어 보세요.",
  other_field: "호텔, 게임, 편의점 중 하나라면 이 문제를 어떻게 풀고 있을까요?",
  child: "초등학생이 이 문제를 푼다면 어떤 방법을 낼까요?",
  one_minute: "1분 안에 끝나야 한다면 무엇을 빼야 할까요?",
  peers: "이 불편을 겪는 사람들이 서로 도울 수 있다면 어떤 모습일까요?",
  nearby: "이미 그 사람 곁에 있는 물건이나 장소 중 이 문제에 쓸 수 있는 건 무엇일까요?",
  million: "백만 명이 동시에 겪는다면, 어떤 방식이어야 할까요?",
  who_pays: "이 문제를 풀어서 돈을 버는 쪽은 누구일 수 있을까요?",
};
const STAGE: Record<string, string> = { discover: "discover", concrete: "discover", revert: "discover", "5whys": "define", paradox: "define", link: "define", scamper: "develop", widen: "develop", nudge: "develop" };
// 막혔을 때 질문 (backend/prompts/nudge.yaml fixed_questions와 같은 내용)
const NUDGE = [
  "방금 적은 방법을 그 사람이 처음 만나는 순간은 언제, 어디일까요?",
  "방금 적은 방법을 더 쉽게 쓰게 하려면 무엇을 덜어 낼 수 있을까요?",
  "방금 적은 방법을 쓰고 난 바로 다음에는 무엇이 이어지면 좋을까요?",
  "방금 적은 방법을 곁에서 함께해 줄 사람이 있다면 누구일까요?",
  "방금 적은 방법을 다른 장소나 시간에 쓴다면 어떤 모습이 될까요?",
];

function pickFixed(type: string, prev: string[], index: number) {
  const list = FIXED[type];
  if (list[index] && !prev.includes(list[index])) return list[index];
  return list.find((q) => !prev.includes(q)) ?? list[index % list.length];
}

function newQuestion(db: DB, uid: number, type: string, targetType: string, targetId: number, text: string, raw: Json = null) {
  const q = {
    id: id(db), user_id: uid, stage: STAGE[type] ?? "define", question_type: type, target_type: targetType, target_id: targetId,
    question_text: text, reason_text: "데모: 예시 질문", raw_output: raw ?? { question: text }, model_provider: "fixed",
    answer_text: null, feedback: null, created_at: now(),
  };
  db.questions.push(q);
  return q;
}
const qOut = (q: Json) => {
  const { user_id, ...rest } = q; // eslint-disable-line @typescript-eslint/no-unused-vars
  return rest;
};

const DAILY_LIMIT = 30;
const REWARD = { per_idea: 1, idea_daily_max: 3, story_cost: 5, new_area: 2, new_area_daily_max: 2 }; // backend/app/core/config.py 와 같게
function checkLimit(db: DB, uid: number) {
  const today = new Date().toDateString();
  // '생각 넓히기' 10개는 한 번에 만드는 묶음이라 첫 장만 센다 (backend/app/core/limits.py와 같은 규칙)
  const n = db.questions.filter((q) => q.user_id === uid && q.question_text && !(q.question_type === "widen" && q.raw_output?.index > 0) && new Date(q.created_at).toDateString() === today).length;
  const limit = DAILY_LIMIT + (db.extraLimit?.[today] ?? 0);
  if (n >= limit) throw new DemoError(429, { code: "daily_limit", message: `오늘 받을 수 있는 질문 ${limit}개를 모두 썼어요.` });
}

// ---------------- 공통 조회 ----------------
const notFound = (what: string) => new DemoError(404, `${what}을(를) 찾을 수 없어요`);
function own<T extends { id: number; user_id: number }>(list: T[], uid: number, rid: number, what: string): T {
  const x = list.find((i) => i.id === rid);
  if (!x || x.user_id !== uid) throw notFound(what);
  return x;
}
const cardOut = (c: Json) => ({ id: c.id, idea_id: c.idea_id ?? null, text: c.text, is_solution_form: c.is_solution_form, reverted_from: c.reverted_from, lens: c.lens ?? null, source: c.source ?? "user", stage: c.stage ?? "discover", created_at: c.created_at });
const clusterOut = (c: Json) => ({ id: c.id, idea_id: c.idea_id ?? null, name: c.name, statement: c.statement, card_ids: c.card_ids, created_at: c.created_at });
const defOut = (d: Json) => { const { user_id, ...r } = d; return r; }; // eslint-disable-line @typescript-eslint/no-unused-vars
const solOut = (s: Json) => { const { user_id, embedding, ...r } = s; return r; }; // eslint-disable-line @typescript-eslint/no-unused-vars
const feedOut = (f: Json) => { const { embedding, ...r } = f; return r; }; // eslint-disable-line @typescript-eslint/no-unused-vars

const CRITERIA: [string, string][] = [["frequency", "빈도"], ["severity", "심각도"], ["alternative", "대안 불만족"], ["vision_fit", "비전 적합성"], ["evidence", "근거 강도"]];
function evalRows(db: DB, cid: number) {
  return CRITERIA.map(([k, label]) => {
    const e = db.evals.find((x) => x.cluster_id === cid && x.criterion === k);
    return { criterion: k, label, user_score: e?.user_score ?? null, ai_score: e?.ai_score ?? null, ai_reason: e?.ai_reason ?? null };
  });
}
function getEval(db: DB, cid: number, k: string) {
  let e = db.evals.find((x) => x.cluster_id === cid && x.criterion === k);
  if (!e) db.evals.push((e = { cluster_id: cid, criterion: k }));
  return e;
}
const whys = (db: DB, cid: number) => db.questions.filter((q) => q.question_type === "5whys" && q.target_id === cid);
function whysState(db: DB, cid: number) {
  const logs = whys(db, cid);
  const last = logs[logs.length - 1];
  const pending = last && !last.answer_text && last.feedback !== "skip" ? last : null;
  const depth = logs.filter((q) => q.answer_text).length;
  return { done: depth >= 5, depth, question: pending ? qOut(pending) : null, history: logs.map(qOut) };
}
function scoreOut(db: DB, sid: number) {
  const s = db.scores[sid] ?? {};
  const v = [s.new ?? null, s.useful ?? null, s.feasible ?? null];
  return { solution_id: sid, new: v[0], useful: v[1], feasible: v[2], total: v.every((x) => x !== null) ? v[0] + v[1] + v[2] : null, assumptions: s.assumptions ?? [] };
}
// 5Whys 답 살피기: backend/app/services/whys_signal.py의 규칙 부분과 같다 (체험판엔 임베딩이 없어 글자 겹침만)
const W_UNKNOWN = /^(음+|흠+|글쎄요?|어+|그게)?[\s.,…~]*(잘\s*)?(모르겠|몰라|모름|모르겟|막혀|막혔|생각이\s*안|안\s*떠올|떠오르지\s*않|글쎄)/;
const W_FILLER = /^(그냥|딱히|별로|없어|없음|없어요|글쎄|음+|흠+|ㅇㅇ|ㄴㄴ|ㅎ+|ㅋ+|\?+|\.+|-+)$/;
const W_NATURE = /(^(사람은|사람이란|인간이란|사람이라면)\s|본성|본능|천성|인간은|인간이니까|인간이라서|사람은\s*(원래|누구나|다)|사람이니까|누구나\s*다|원래\s*(다\s*그|사람|그래|그렇|그런)|다들\s*원래|원래\s*귀찮|(찾는|하는|좋아하는|싫어하는)\s*동물)/;
const W_SOCIETY = /(사회\s*구조|구조적|자본주의|경쟁\s*사회|사회가\s*(원래|그렇|경쟁|그런)|세상이\s*(원래|그렇|그런)|한국\s*사회|어쩔\s*수\s*없(는\s*(일|거|것)|잖|[어지다죠][.!~]*$)|문화가\s*원래|시스템이\s*원래)/;
const wContent = (t: string) => t.replace(/[\s.,!?~…·'"“”‘’()\-]/g, "");
function charOverlap(a: string, b: string) {
  const x = wContent(a), y = wContent(b);
  if (!x || !y) return 0;
  if (x.length >= 4 && y.length >= 4 && (x.includes(y) || y.includes(x))) return 1;
  const bi = (s: string) => new Set(s.length > 1 ? Array.from({ length: s.length - 1 }, (_, i) => s.slice(i, i + 2)) : [s]);
  const A = bi(x), B = bi(y);
  const inter = [...A].filter((g) => B.has(g)).length;
  return inter / (A.size + B.size - inter);
}
function whysSignal(answer: string, prev: string[], statement?: string | null) {
  const text = answer.trim(), content = wContent(text);
  const base = { candidate: null as string | null, similar_to: null as string | null };
  if (!content || W_UNKNOWN.test(text) || W_FILLER.test(content)) return { ...base, kind: "stuck", reason: "unknown" };
  const candidate = prev.length ? prev[prev.length - 1] : null;
  if (W_SOCIETY.test(text)) return { ...base, kind: "bedrock", reason: "society", candidate };
  if (W_NATURE.test(text)) return { ...base, kind: "bedrock", reason: "nature", candidate };
  const earlier = [...prev.filter((a) => a.trim()), ...(statement?.trim() ? [statement] : [])];
  for (const p of [...earlier].reverse()) if (charOverlap(text, p) >= 0.6) return { ...base, kind: "stuck", reason: "repeat", similar_to: p };
  if (content.length < 4) return { ...base, kind: "stuck", reason: "short" };
  return null;
}
const isSolutionForm = (t: string) => /앱|만들|서비스|기능|플랫폼|하면 좋겠|시스템|기계|로봇/.test(t);

// ---------------- 라우터 ----------------
type Handler = (m: RegExpMatchArray, body: Json, db: DB, uid: number) => Json;
const routes: [string, RegExp, Handler][] = [];
let query = new URLSearchParams(); // 지금 처리 중인 요청의 ?쿼리
const on = (method: string, path: string, h: Handler) =>
  routes.push([method, new RegExp("^" + path.replace(/:(\w+)/g, "(\\d+)") + "(?:\\?.*)?$"), h]);

on("GET", "/auth/me", (_m, _b, db, uid) => {
  const u = db.users.find((x) => x.id === uid);
  if (!u) throw new DemoError(401, "로그인이 필요해요");
  return { token: `demo.${u.id}`, user_id: u.id, nickname: u.nickname };
});

// 메인 기록 → 하나 골라 키우기
const ideaOut = (db: DB, i: Json) => {
  const cids = db.clusters.filter((c) => c.idea_id === i.id).map((c) => c.id);
  const map = db.maps.find((m) => mapRoot(m).idea_id === i.id);
  return {
    id: i.id,
    raw_text: i.raw_text,
    growing_since: i.growing_since,
    card_count: db.cards.filter((c) => c.idea_id === i.id).length,
    cluster_count: cids.length,
    definition_count: new Set(db.defs.filter((d) => cids.includes(d.cluster_id)).map((d) => d.cluster_id)).size,
    origin_idea_id: i.origin_idea_id ?? null,
    origin_stage: i.origin_stage ?? null,
    origin_text: i.origin_idea_id ? db.ideas.find((x) => x.id === i.origin_idea_id)?.raw_text ?? null : null,
    map_id: map?.id ?? null,
    map_branches: map ? map.nodes.length - 1 : 0,
    created_at: i.created_at,
  };
};
const growingIdea = (db: DB, uid: number, iid: number) => {
  const i = own(db.ideas, uid, iid, "기록");
  if (!i.growing_since) throw new DemoError(400, "먼저 이 기록으로 키우기를 시작해 주세요");
  return i;
};
const newCard = (db: DB, uid: number, ideaId: number, text: string) => {
  const c: Json = { id: id(db), user_id: uid, idea_id: ideaId, text: text.trim(), is_solution_form: null, reverted_from: null, lens: null, embedding: embed(text), created_at: now() };
  db.cards.push(c);
  return c;
};
on("POST", "/ideas", (_m, b, db, uid) => {
  if (b.origin_idea_id) own(db.ideas, uid, b.origin_idea_id, "기록");
  const i = {
    id: id(db), user_id: uid, raw_text: b.raw_text.trim(), growing_since: null,
    origin_idea_id: b.origin_idea_id ?? null, origin_stage: b.origin_idea_id ? b.origin_stage ?? null : null, created_at: now(),
  };
  db.ideas.push(i);
  // 기록하면 리워드 (하루 상한) — backend/app/services/rewards.py 와 같은 규칙
  const today = new Date().toDateString();
  if (db.rewards.filter((r) => r.user_id === uid && r.reason === "idea" && new Date(r.created_at).toDateString() === today).length < REWARD.idea_daily_max)
    db.rewards.push({ user_id: uid, delta: REWARD.per_idea, reason: "idea", created_at: now() });
  return ideaOut(db, i);
});
on("GET", "/ideas", (_m, _b, db, uid) => {
  const g = query.get("growing");
  return db.ideas
    .filter((i) => i.user_id === uid && (g === null || (g === "true") === !!i.growing_since))
    .sort((a, b) => b.id - a.id)
    .map((i) => ideaOut(db, i));
});
on("GET", "/ideas/:id", (m, _b, db, uid) => ideaOut(db, own(db.ideas, uid, +m[1], "기록")));
on("PATCH", "/ideas/:id", (m, b, db, uid) => {
  const i = own(db.ideas, uid, +m[1], "기록");
  i.raw_text = b.raw_text.trim();
  return ideaOut(db, i);
});
on("DELETE", "/ideas/:id", (m, _b, db, uid) => {
  const i = own(db.ideas, uid, +m[1], "기록");
  if (i.growing_since) throw new DemoError(400, "키우기 시작한 기록은 지울 수 없어요");
  db.ideas = db.ideas.filter((x) => x !== i);
});
on("POST", "/ideas/:id/grow", (m, _b, db, uid) => {
  const i = own(db.ideas, uid, +m[1], "기록");
  if (!i.growing_since) {
    i.growing_since = now();
    newCard(db, uid, i.id, i.raw_text); // 기록 문장이 발견 단계의 첫 카드
  }
  return ideaOut(db, i);
});

// ---------------- 마인드맵 (backend/app/api/mindmaps.py 와 같은 규칙, 글에서 만들기는 서버에서만) ----------------
const mapRoot = (m: Json) => m.nodes.find((n: Json) => n.parent_id === null);
const mapSummary = (m: Json) => ({ id: m.id, title: mapRoot(m).text, origin: "user", node_count: m.nodes.length, created_at: m.created_at });
const mapOut = (m: Json) => ({ ...mapSummary(m), file_name: null, nodes: m.nodes, undo: m.edits?.at(-1)?.kind ?? null, details_todo: false });
/** 되돌리기: 바꾸기 전 가지들을 통째로 남긴다 */
const mapRemember = (m: Json, kind: string) => (m.edits = [...(m.edits ?? []), { kind, nodes: m.nodes.map((n: Json) => ({ ...n })) }].slice(-20));
const mapNode = (db: DB, parent_id: number | null, text: string, idea_id: number | null = null) => ({ id: id(db), parent_id, text: text.trim(), note: null, detail: null, source: "user", idea_id, card_id: null });
const mapSubtree = (m: Json, nid: number): number[] => [nid, ...m.nodes.filter((n: Json) => n.parent_id === nid).flatMap((n: Json) => mapSubtree(m, n.id))];
/** 이 가지에 이어진 기록. 없으면 하나 남긴다 */
function mapIdea(db: DB, uid: number, n: Json): Json {
  let idea = db.ideas.find((i) => i.id === n.idea_id);
  if (!idea) {
    idea = { id: id(db), user_id: uid, raw_text: n.text, growing_since: null, origin_idea_id: null, origin_stage: null, created_at: now() };
    db.ideas.push(idea);
    n.idea_id = idea.id;
  }
  return idea;
}
/** 중심 주제를 고치면 남긴 기록의 이름도 따라간다 */
function mapRetitle(db: DB, n: Json, text: string) {
  const idea = n.parent_id === null && db.ideas.find((i) => i.id === n.idea_id);
  if (idea && !idea.growing_since && idea.raw_text === n.text) idea.raw_text = text;
}
function mapOfNode(db: DB, uid: number, nid: number): [Json, Json] {
  const m = db.maps.find((x) => x.user_id === uid && x.nodes.some((n: Json) => n.id === nid));
  if (!m) throw notFound("가지");
  return [m, m.nodes.find((n: Json) => n.id === nid)];
}
on("GET", "/mindmaps", (_m, _b, db, uid) => db.maps.filter((m) => m.user_id === uid).sort((a, b) => b.id - a.id).map(mapSummary));
on("POST", "/mindmaps/from-text", () => {
  throw new DemoError(400, "체험판에서는 대화로 만들기를 쓸 수 없어요. 직접 펼치기를 써 보세요.");
});
on("POST", "/mindmaps", (_m, b, db, uid) => {
  const idea = b.idea_id ? own(db.ideas, uid, b.idea_id, "기록") : null;
  const had = idea && db.maps.find((m) => m.user_id === uid && mapRoot(m).idea_id === idea.id);
  if (had) return mapOut(had);
  const m = { id: id(db), user_id: uid, nodes: [mapNode(db, null, idea?.raw_text ?? b.text, idea?.id ?? null)], created_at: now() };
  db.maps.push(m);
  return mapOut(m);
});
on("GET", "/mindmaps/:id", (m, _b, db, uid) => mapOut(own(db.maps, uid, +m[1], "마인드맵")));
on("DELETE", "/mindmaps/:id", (m, _b, db, uid) => {
  const x = own(db.maps, uid, +m[1], "마인드맵");
  db.maps = db.maps.filter((y) => y !== x);
});
on("POST", "/mindmaps/:id/nodes", (m, b, db, uid) => {
  const x = own(db.maps, uid, +m[1], "마인드맵");
  mapRemember(x, "add");
  x.nodes.push(mapNode(db, b.parent_id, b.text));
  return mapOut(x);
});
on("PATCH", "/mindmap-nodes/:id", (m, b, db, uid) => {
  const [x, n] = mapOfNode(db, uid, +m[1]);
  if (b.text && b.text.trim() !== n.text) {
    mapRemember(x, "edit");
    mapRetitle(db, n, b.text.trim());
    n.text = b.text.trim();
  }
  if (b.parent_id && b.parent_id !== n.parent_id) {
    if (n.parent_id === null) throw new DemoError(400, "중심 주제는 옮길 수 없어요");
    if (mapSubtree(x, n.id).includes(b.parent_id)) throw new DemoError(400, "그 자리로는 옮길 수 없어요");
    mapRemember(x, "move");
    n.parent_id = b.parent_id;
    x.nodes = [...x.nodes.filter((y: Json) => y !== n), n]; // 새 자리의 맨 끝으로
  }
  return mapOut(x);
});
on("DELETE", "/mindmap-nodes/:id", (m, _b, db, uid) => {
  const [x, n] = mapOfNode(db, uid, +m[1]);
  if (n.parent_id === null) throw new DemoError(400, "중심 주제는 지울 수 없어요");
  const gone = mapSubtree(x, n.id);
  mapRemember(x, "delete");
  x.nodes = x.nodes.filter((y: Json) => !gone.includes(y.id));
  return mapOut(x);
});
on("POST", "/mindmaps/:id/undo", (m, _b, db, uid) => {
  const x = own(db.maps, uid, +m[1], "마인드맵");
  const last = x.edits?.pop();
  if (!last) throw new DemoError(400, "되돌릴 것이 없어요");
  mapRetitle(db, mapRoot(x), mapRoot(last).text);
  x.nodes = last.nodes.map((n: Json) => {
    const cur = x.nodes.find((y: Json) => y.id === n.id); // 그사이 시작한 주제는 그대로 둔다
    return cur ? { ...n, idea_id: cur.idea_id, card_id: cur.card_id } : n;
  });
  return mapOut(x);
});
on("POST", "/mindmaps/:id/record", (m, _b, db, uid) => ideaOut(db, mapIdea(db, uid, mapRoot(own(db.maps, uid, +m[1], "마인드맵")))));
// 체험판에는 AI가 없어서 화면이 다른 주제의 예시를 보여 준다
on("POST", "/mindmaps/:id/problems", () => ({ about: null, problems: [], needs_ok: false }));
on("POST", "/mindmaps/:id/start", (m, b, db, uid) => {
  const x = own(db.maps, uid, +m[1], "마인드맵");
  const topic = x.nodes.find((n: Json) => n.id === b.node_id);
  if (b.to === "develop" && !b.hmw_text?.trim()) throw new DemoError(400, "어떤 문제를 풀지 한 문장으로 적어 주세요");
  const idea = mapIdea(db, uid, topic);
  idea.growing_since ??= now();
  const wanted = [topic, ...x.nodes.filter((n: Json) => b.keep_ids.includes(n.id))];
  const ids = wanted.map((n: Json) => {
    const c = db.cards.find((y) => y.idea_id === idea.id && (y.id === n.card_id || (n === topic && y.text === n.text))) ?? newCard(db, uid, idea.id, n.text);
    return (n.card_id = c.id);
  });
  let definition_id = null;
  if (b.to === "develop") {
    const c = { id: id(db), user_id: uid, idea_id: idea.id, name: topic.text.slice(0, 80), statement: topic.text, card_ids: ids, created_at: now() };
    db.clusters.push(c);
    const kept = wanted.slice(1, 9).map((n: Json) => n.text).join(", ") || topic.text;
    const d = {
      id: id(db), cluster_id: c.id, user_id: uid, who: b.who?.trim() || "이 불편을 겪는 사람", need: topic.text,
      insight: `마인드맵에서 펼친 생각: ${kept}`, hmw_text: b.hmw_text.trim(), version: 1, source: "mindmap", created_at: now(),
    };
    db.defs.push(d);
    definition_id = d.id;
  }
  return { idea: ideaOut(db, idea), definition_id };
});

// 가져온 생각 줄이기·더 가져오기
function ideaMapOf(db: DB, uid: number, iid: number) {
  own(db.ideas, uid, iid, "기록");
  const map = db.maps.find((x) => x.nodes.some((n: Json) => n.idea_id === iid));
  if (!map) return null;
  const topic = map.nodes.find((n: Json) => n.idea_id === iid);
  const auto = new Set(db.defs.filter((d) => d.source === "mindmap").map((d) => d.cluster_id));
  const locked = mapSubtree(map, topic.id).slice(1).filter((nid) => {
    const n = map.nodes.find((x: Json) => x.id === nid);
    const c = db.cards.find((x) => x.id === n.card_id && x.idea_id === iid);
    return c && (c.text !== n.text || c.lens || c.reverted_from || db.clusters.some((k) => !auto.has(k.id) && k.card_ids.includes(c.id)) || db.questions.some((q) => q.target_type === "card" && q.target_id === c.id));
  });
  return { map: mapOut(map), node_id: topic.id as number, locked };
}
on("GET", "/ideas/:id/map", (m, _b, db, uid) => ideaMapOf(db, uid, +m[1]));
on("POST", "/ideas/:id/map/return", (m, b, db, uid) => {
  const from = ideaMapOf(db, uid, +m[1]);
  if (!from || b.node_ids.some((i: number) => i === from.node_id || from.locked.includes(i))) throw new DemoError(400, "맵으로 되돌릴 수 없는 생각이 있어요");
  const nodes = db.maps.find((x) => x.id === from.map.id)!.nodes.filter((n: Json) => b.node_ids.includes(n.id));
  const gone = nodes.map((n: Json) => n.card_id);
  db.cards = db.cards.filter((c) => !gone.includes(c.id));
  db.clusters.forEach((c) => (c.card_ids = c.card_ids.filter((x: number) => !gone.includes(x))));
  nodes.forEach((n: Json) => (n.card_id = null));
  return ideaMapOf(db, uid, +m[1]);
});

// Discover (키우는 주제 안에서 발산)
on("GET", "/ideas/:id/cards", (m, _b, db, uid) => {
  const i = own(db.ideas, uid, +m[1], "기록");
  return db.cards.filter((c) => c.idea_id === i.id).sort((a, b) => b.id - a.id).map(cardOut);
});
on("POST", "/ideas/:id/cards", (m, b, db, uid) => {
  const i = growingIdea(db, uid, +m[1]);
  let lens = b.lens ?? null;
  if (b.question_log_id != null) {
    const q = db.questions.find((x) => x.id === b.question_log_id && x.user_id === uid);
    if (!q || q.target_type !== "idea" || q.target_id !== i.id) throw new DemoError(400, "이 주제의 질문이 아니에요");
    lens = lens ?? q.raw_output?.lens ?? null;
  }
  const c = newCard(db, uid, i.id, b.text);
  c.lens = lens;
  return cardOut(c);
});

// 생각 메모: 질문과 상관없이 이 주제에 남기는 생각 (적은 단계를 함께)
on("POST", "/ideas/:id/memos", (m, b, db, uid) => {
  const i = growingIdea(db, uid, +m[1]);
  const c = newCard(db, uid, i.id, b.text.trim());
  c.source = "memo";
  c.stage = b.stage;
  return cardOut(c);
});

// 발견 단계 갈래 질문 (주제 단위)
const LENS_ORDER = ["assumption", "who", "context", "workaround", "verify"];
const discoverOf = (db: DB, iid: number) => db.questions.filter((q) => q.question_type === "discover" && q.target_type === "idea" && q.target_id === iid);
on("GET", "/ideas/:id/discover", (m, _b, db, uid) => discoverOf(db, own(db.ideas, uid, +m[1], "기록").id).map(qOut));
on("POST", "/ideas/:id/discover", (m, b, db, uid) => {
  const i = growingIdea(db, uid, +m[1]);
  checkLimit(db, uid);
  const logs = discoverOf(db, i.id);
  const count = (k: string) => logs.filter((q) => q.raw_output?.lens === k).length;
  const lens: string = b?.lens ?? LENS_ORDER.reduce((best, k) => (count(k) < count(best) ? k : best), LENS_ORDER[0]);
  const prev = logs.filter((q) => q.raw_output?.lens === lens).map((q) => q.question_text);
  const openers = OPENERS[lens];
  const text = !prev.length && openers ? openers[Math.floor(Math.random() * openers.length)] : pickFixed(`discover:${lens}`, prev, prev.length);
  return qOut(newQuestion(db, uid, "discover", "idea", i.id, text, { question: text, lens }));
});
on("PATCH", "/cards/:id", (m, b, db, uid) => {
  const c = own(db.cards, uid, +m[1], "카드");
  Object.assign(c, { text: b.text.trim(), embedding: embed(b.text), is_solution_form: null });
  return cardOut(c);
});
on("DELETE", "/cards/:id", (m, _b, db, uid) => {
  const c = own(db.cards, uid, +m[1], "카드");
  db.cards = db.cards.filter((x) => x !== c);
  db.clusters.forEach((cl) => (cl.card_ids = cl.card_ids.filter((x: number) => x !== c.id)));
});
on("GET", "/cards/:id/questions", (m, _b, db, uid) => {
  own(db.cards, uid, +m[1], "카드");
  return db.questions.filter((q) => q.target_type === "card" && q.target_id === +m[1]).map(qOut);
});
on("POST", "/cards/:id/question", (m, _b, db, uid) => {
  checkLimit(db, uid);
  const c = own(db.cards, uid, +m[1], "카드");
  if (c.is_solution_form === null && !c.reverted_from) c.is_solution_form = isSolutionForm(c.text);
  const type = c.is_solution_form && !c.reverted_from ? "revert" : "concrete";
  const prev = db.questions.filter((q) => q.target_type === "card" && q.target_id === c.id && q.question_type === type).map((q) => q.question_text);
  const text = pickFixed(type, prev, prev.length);
  const raw = type === "revert" ? { question: text, suggestion: `${c.text.replace(/(앱|서비스|기능|플랫폼)(을|를)?\s*(만들자|만들기|만들면 좋겠다)?/g, "").trim()} 때문에 불편하다` } : null;
  return qOut(newQuestion(db, uid, type, "card", c.id, text, raw));
});
on("POST", "/cards/:id/revert", (m, b, db, uid) => {
  const c = own(db.cards, uid, +m[1], "카드");
  if (!c.reverted_from) c.reverted_from = c.text;
  Object.assign(c, { text: b.text.trim(), is_solution_form: false, embedding: embed(b.text) });
  return cardOut(c);
});

// 질문 공통
on("POST", "/questions/:id/answer", (m, b, db, uid) => {
  const q = own(db.questions, uid, +m[1], "질문");
  q.answer_text = b.answer_text.trim();
  return qOut(q);
});
on("POST", "/questions/:id/feedback", (m, b, db, uid) => {
  const q = own(db.questions, uid, +m[1], "질문");
  q.feedback = b.feedback;
  return qOut(q);
});

// Define: 묶기
on("GET", "/ideas/:id/clusters", (m, _b, db, uid) => {
  const i = own(db.ideas, uid, +m[1], "기록");
  return db.clusters.filter((c) => c.idea_id === i.id).map(clusterOut);
});
on("POST", "/ideas/:id/clusters", (m, b, db, uid) => {
  const i = growingIdea(db, uid, +m[1]);
  const c = { id: id(db), user_id: uid, idea_id: i.id, name: b.name.trim(), statement: b.statement ?? null, card_ids: [] as number[], created_at: now() };
  db.clusters.push(c);
  return clusterOut(c);
});
on("PATCH", "/clusters/:id", (m, b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  if (b.name != null) c.name = b.name.trim();
  if (b.statement != null) c.statement = b.statement.trim();
  return clusterOut(c);
});
on("DELETE", "/clusters/:id", (m, _b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  if (db.defs.some((d) => d.cluster_id === c.id)) throw new DemoError(400, "풀 문제까지 정한 묶음은 지울 수 없어요");
  db.clusters = db.clusters.filter((x) => x !== c);
});
on("POST", "/clusters/:id/members", (m, b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  const card = own(db.cards, uid, b.card_id, "카드");
  if (card.idea_id !== c.idea_id) throw new DemoError(400, "같은 주제의 카드만 묶을 수 있어요");
  if (!c.card_ids.includes(b.card_id)) c.card_ids.push(b.card_id);
  return clusterOut(c);
});
on("DELETE", "/clusters/:id/members/:card", (m, _b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  c.card_ids = c.card_ids.filter((x: number) => x !== +m[2]);
  return clusterOut(c);
});
on("GET", "/clusters/:id/hints", (m, _b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  const members = db.cards.filter((x) => c.card_ids.includes(x.id));
  const center = members.length ? centroid(members.map((x) => x.embedding)) : embed(c.statement || c.name);
  return db.cards
    .filter((x) => x.idea_id === c.idea_id && !c.card_ids.includes(x.id))
    .map((x) => ({ card: cardOut(x), similarity: +cos(x.embedding, center).toFixed(4) }))
    .sort((a, b) => b.similarity - a.similarity)
    .slice(0, 3);
});

// Define: 5Whys · 역설 · 연결고리
on("GET", "/clusters/:id/fivewhys", (m, _b, db, uid) => (own(db.clusters, uid, +m[1], "묶음"), whysState(db, +m[1])));
on("POST", "/clusters/:id/fivewhys/check", (m, b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  const answered = whys(db, c.id).filter((q) => q.answer_text).map((q) => q.answer_text as string);
  return { signal: whysSignal(String(b.answer_text ?? ""), answered, c.statement) };
});
on("POST", "/clusters/:id/fivewhys/next", (m, _b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  const other = query.get("angle") === "other";
  if (other) {
    const last = whys(db, c.id).at(-1);
    if (last && !last.answer_text && last.feedback !== "skip") last.feedback = "skip";
  }
  const st = whysState(db, c.id);
  if (st.question || st.done) return st;
  if (!c.card_ids.length) throw new DemoError(400, "묶음에 카드를 하나 이상 넣어 주세요");
  if (!c.statement?.trim()) throw new DemoError(400, "묶음을 한 문장으로 먼저 적어 주세요");
  checkLimit(db, uid);
  const prev = whys(db, c.id).map((q) => q.question_text);
  // 깊이마다 보는 곳이 다른 고정 질문 (backend/prompts/fivewhys.yaml v2). 바로 앞 답은 화면이 질문 위에 보여 준다.
  const text = other ? pickFixed("5whys:other", prev, 0) : pickFixed("5whys", prev, st.depth);
  newQuestion(db, uid, "5whys", "cluster", c.id, text);
  return whysState(db, c.id);
});
on("GET", "/clusters/:id/paradox", (m, _b, db, uid) => (own(db.clusters, uid, +m[1], "묶음"), db.questions.filter((q) => q.question_type === "paradox" && q.target_id === +m[1]).map(qOut)));
on("POST", "/clusters/:id/paradox", (m, _b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  if (!c.card_ids.length) throw new DemoError(400, "묶음에 카드를 하나 이상 넣어 주세요");
  checkLimit(db, uid);
  const prev = db.questions.filter((q) => q.question_type === "paradox" && q.target_id === c.id).map((q) => q.question_text);
  return qOut(newQuestion(db, uid, "paradox", "cluster", c.id, pickFixed("paradox", prev, prev.length)));
});
on("GET", "/links", (_m, _b, db, uid) => {
  const iid = query.get("idea_id");
  const ids = iid ? db.clusters.filter((c) => c.idea_id === +iid).map((c) => c.id) : null;
  return db.questions
    .filter((q) => q.user_id === uid && q.question_type === "link" && (!ids || ids.includes(q.target_id)))
    .map(qOut);
});
on("POST", "/links", (_m, b, db, uid) => {
  const ids: number[] = [...new Set<number>(b.cluster_ids)].sort((x, y) => x - y);
  if (ids.length < 2) throw new DemoError(400, "묶음을 두 개 이상 골라 주세요");
  const cls = ids.map((i) => own(db.clusters, uid, i, "묶음"));
  if (new Set(cls.map((c) => c.idea_id)).size > 1) throw new DemoError(400, "같은 주제 안의 묶음끼리만 이어 볼 수 있어요");
  checkLimit(db, uid);
  const prev = db.questions.filter((q) => q.user_id === uid && q.question_type === "link").map((q) => q.question_text);
  return qOut(newQuestion(db, uid, "link", "cluster_set", ids[0], pickFixed("link", prev, prev.length)));
});

// Define: 평가
on("GET", "/clusters/:id/evaluation", (m, _b, db, uid) => (own(db.clusters, uid, +m[1], "묶음"), evalRows(db, +m[1])));
on("PUT", "/clusters/:id/evaluation", (m, b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  for (const [k, v] of Object.entries(b.scores)) getEval(db, c.id, k).user_score = v;
  return evalRows(db, c.id);
});
on("POST", "/clusters/:id/evaluation/ai", (m, _b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  if (evalRows(db, c.id).some((r) => !r.user_score)) throw new DemoError(400, "다섯 기준에 먼저 직접 점수를 매겨 주세요");
  const cards = c.card_ids.length;
  const answers = whys(db, c.id).filter((q) => q.answer_text).length;
  const ai: Record<string, [number, string]> = {
    frequency: [Math.min(5, 2 + cards), cards >= 2 ? `비슷한 카드가 ${cards}장 모여 있어 자주 겪는 일로 보여요.` : "카드가 한 장이라 얼마나 자주인지는 아직 알기 어려워요."],
    severity: [3, "카드에 손해나 고통의 크기가 직접 적혀 있지 않아 보통으로 봤어요."],
    alternative: [3, "지금 어떻게 버티는지가 드러나면 더 정확히 볼 수 있어요."],
    vision_fit: [answers >= 3 ? 4 : 2, answers >= 3 ? "5Whys에 꾸준히 답한 걸 보면 계속 붙잡을 이유가 있어 보여요." : "이 문제를 계속 붙잡을 이유는 아직 글에서 잘 보이지 않아요."],
    evidence: [answers >= 3 ? 4 : 2, answers >= 3 ? "직접 겪은 장면과 이유가 문답에 남아 있어요." : "실제 경험보다 추측에 가까운 문장이 많아요."],
  };
  for (const [k, [s, r]] of Object.entries(ai)) Object.assign(getEval(db, c.id, k), { ai_score: s, ai_reason: `데모: ${r}` });
  return evalRows(db, c.id);
});

// Define: 문제 정의
const defsOf = (db: DB, cid: number) => db.defs.filter((d) => d.cluster_id === cid).sort((a, b) => b.version - a.version);
on("GET", "/clusters/:id/definition", (m, _b, db, uid) => {
  own(db.clusters, uid, +m[1], "묶음");
  const ds = defsOf(db, +m[1]).map(defOut);
  return { latest: ds[0] ?? null, versions: ds };
});
on("POST", "/clusters/:id/definition/draft", (m, _b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  const answers = whys(db, c.id).filter((q) => q.answer_text);
  const insight = answers.length ? answers[answers.length - 1].answer_text : (c.statement ?? c.name);
  const stmt = (c.statement || c.name).replace(/[.。]$/, "");
  const q = newQuestion(db, uid, "define_hmw", "cluster", c.id, "");
  const draft = { who: "이 불편함을 자주 겪는 사람", need: `${stmt}는 상황을 덜 겪는 것`, insight: `${insight}`, hmw: `어떻게 하면 ${stmt}는 상황을 줄일 수 있을까?` };
  q.raw_output = draft;
  q.question_text = "";
  return { who: draft.who, need: draft.need, insight: draft.insight, hmw_text: draft.hmw, draft_log_id: q.id };
});
on("POST", "/clusters/:id/definition", (m, b, db, uid) => {
  const c = own(db.clusters, uid, +m[1], "묶음");
  const f = { who: b.who.trim(), need: b.need.trim(), insight: b.insight.trim(), hmw_text: b.hmw_text.trim() };
  let source = "user";
  if (b.draft_log_id) {
    const d = db.questions.find((q) => q.id === b.draft_log_id)?.raw_output ?? {};
    source = d.who === f.who && d.need === f.need && d.insight === f.insight && d.hmw === f.hmw_text ? "ai" : "edited";
  }
  const d = { id: id(db), cluster_id: c.id, user_id: uid, ...f, version: (defsOf(db, c.id)[0]?.version ?? 0) + 1, source, created_at: now() };
  db.defs.push(d);
  return defOut(d);
});
on("GET", "/definitions", (_m, _b, db, uid) => {
  const latest = new Map<number, Json>();
  const iid = query.get("idea_id");
  const cids = iid ? db.clusters.filter((c) => c.idea_id === +iid).map((c) => c.id) : null;
  db.defs.filter((d) => d.user_id === uid && (!cids || cids.includes(d.cluster_id))).sort((a, b) => b.version - a.version).forEach((d) => latest.has(d.cluster_id) || latest.set(d.cluster_id, d));
  return [...latest.values()].sort((a, b) => b.id - a.id).map(defOut);
});

// Develop
const solsOf = (db: DB, did: number) => db.solutions.filter((s) => s.definition_id === did).sort((a, b) => a.id - b.id);
on("GET", "/definitions/:id/solutions", (m, _b, db, uid) => (own(db.defs, uid, +m[1], "풀 문제"), solsOf(db, +m[1]).map(solOut)));
on("POST", "/definitions/:id/solutions", (m, b, db, uid) => {
  const d = own(db.defs, uid, +m[1], "풀 문제");
  let type = b.scamper_type ?? null;
  if (b.question_log_id) {
    const q = own(db.questions, uid, b.question_log_id, "카드");
    type = type ?? q.raw_output?.type ?? null;
    q.answer_text = b.text.trim();
  }
  const s = { id: id(db), definition_id: d.id, user_id: uid, text: b.text.trim(), scamper_type: type, question_log_id: b.question_log_id ?? null, group_id: null, source: "user", embedding: embed(b.text), created_at: now() };
  db.solutions.push(s);
  return solOut(s);
});
on("PATCH", "/solutions/:id", (m, b, db, uid) => {
  const s = own(db.solutions, uid, +m[1], "해결책");
  Object.assign(s, { text: b.text.trim(), embedding: embed(b.text) });
  return solOut(s);
});
on("DELETE", "/solutions/:id", (m, _b, db, uid) => {
  const s = own(db.solutions, uid, +m[1], "해결책");
  db.solutions = db.solutions.filter((x) => x !== s);
  db.tests = db.tests.filter((t) => t.solution_id !== s.id);
  delete db.scores[s.id];
});
on("GET", "/definitions/:id/scamper", (m, _b, db, uid) => (own(db.defs, uid, +m[1], "풀 문제"), db.questions.filter((q) => q.question_type === "scamper" && q.target_id === +m[1]).map(qOut)));
on("POST", "/definitions/:id/scamper", (m, b, db, uid) => {
  const d = own(db.defs, uid, +m[1], "풀 문제");
  checkLimit(db, uid);
  const used = new Set(db.questions.filter((q) => q.question_type === "scamper" && q.target_id === d.id).map((q) => q.raw_output?.type));
  const shuffle = (a: string[]) => a.map((x) => [Math.random(), x] as const).sort((p, q) => p[0] - q[0]).map((p) => p[1]);
  const all = Object.keys(SCAMPER);
  const types = [...shuffle(all.filter((t) => !used.has(t))), ...shuffle(all.filter((t) => used.has(t)))].slice(0, b.count ?? 4);
  return types.map((t) => qOut(newQuestion(db, uid, "scamper", "definition", d.id, SCAMPER[t], { type: t })));
});
// 생각 넓히기: 실제 앱은 AI가 문제 정의에 맞게 다시 쓴다. 체험판은 고정 질문 그대로 (backend/prompts/widen.yaml fixed_map)
on("POST", "/definitions/:id/widen", (m, _b, db, uid) => {
  const d = own(db.defs, uid, +m[1], "풀 문제");
  const saved = db.questions.filter((q) => q.question_type === "widen" && q.target_id === d.id);
  if (saved.length) return saved.map(qOut);
  checkLimit(db, uid);
  return Object.entries(WIDEN).map(([t, text], index) => qOut(newQuestion(db, uid, "widen", "definition", d.id, text, { type: t, index })));
});
// 막혔을 때 질문 하나: 실제 앱은 AI가 적은 해결책을 보고 묻는다. 네 번에 한 번은 다른 쪽 (backend/app/api/develop.py FAR_EVERY)
on("POST", "/definitions/:id/nudge", (m, _b, db, uid) => {
  const d = own(db.defs, uid, +m[1], "풀 문제");
  if (!solsOf(db, d.id).length) throw new DemoError(400, "해결책을 하나 이상 적은 뒤에 받을 수 있어요");
  checkLimit(db, uid);
  const prev = db.questions.filter((q) => q.question_type === "nudge" && q.target_id === d.id).map((q) => q.question_text);
  const far = prev.length % 4 === 3;
  const pool = far ? Object.values(WIDEN) : NUDGE;
  const fresh = pool.filter((q) => !prev.includes(q));
  const from = fresh.length ? fresh : pool;
  return qOut(newQuestion(db, uid, "nudge", "definition", d.id, from[Math.floor(Math.random() * from.length)], { kind: far ? "far" : "follow" }));
});
on("POST", "/definitions/:id/solutions/group", (m, _b, db, uid) => {
  own(db.defs, uid, +m[1], "풀 문제");
  const sols = solsOf(db, +m[1]);
  const reps: Json[] = [];
  for (const s of sols) {
    let best: Json = null, bestSim = 0.85;
    for (const r of reps) {
      const sim = cos(s.embedding, r.embedding);
      if (sim >= bestSim) [best, bestSim] = [r, sim];
    }
    if (best) s.group_id = best.id;
    else {
      reps.push(s);
      s.group_id = s.id;
    }
  }
  const groups = new Map<number, Json[]>();
  sols.forEach((s) => groups.set(s.group_id, [...(groups.get(s.group_id) ?? []), solOut(s)]));
  return [...groups.entries()].map(([g, ss]) => ({ group_id: g, solutions: ss }));
});

// Deliver
on("GET", "/definitions/:id/scores", (m, _b, db, uid) => (own(db.defs, uid, +m[1], "풀 문제"), solsOf(db, +m[1]).map((s) => scoreOut(db, s.id))));
on("PUT", "/solutions/:id/score", (m, b, db, uid) => {
  const s = own(db.solutions, uid, +m[1], "해결책");
  const sc = (db.scores[s.id] ??= { assumptions: [] });
  for (const k of ["new", "useful", "feasible"]) if (b[k] != null) sc[k] = b[k];
  if (b.assumptions) sc.assumptions = b.assumptions;
  return scoreOut(db, s.id);
});
on("POST", "/solutions/:id/assumptions/ai", (m, _b, db, uid) => {
  const s = own(db.solutions, uid, +m[1], "해결책");
  const sc = (db.scores[s.id] ??= { assumptions: [] });
  const proposals = [
    "이 불편함을 겪는 사람이 실제로 자주 이 상황에 놓인다",
    `사람들이 “${s.text.slice(0, 20)}”을(를) 한 번 써 보고 또 쓰고 싶어 한다`,
    "지금 가진 시간과 돈으로 작은 시험판을 만들 수 있다",
    "지금 쓰는 다른 방법보다 확실히 편하다고 느낀다",
  ];
  const have = new Set(sc.assumptions.map((a: Json) => a.text));
  proposals.forEach((t) => have.has(t) || sc.assumptions.push({ text: t, checked: false, source: "ai" }));
  return scoreOut(db, s.id);
});
on("POST", "/definitions/:id/cards/draft", (m, b, db, uid) => {
  const d = own(db.defs, uid, +m[1], "풀 문제");
  if (!b.solution_ids?.length) throw new DemoError(400, "해결책을 하나 이상 골라 주세요");
  const sol = own(db.solutions, uid, b.solution_ids[0], "해결책");
  const sentence = `${d.who}의 불편함을 ${sol.text.replace(/[.。]$/, "")}(으)로 덜어 주기`;
  const q = newQuestion(db, uid, "one_line_card", "definition", d.id, "", { sentence });
  q.question_text = "";
  return { sentence, reason: "데모: 문제 정의의 '누구'와 고른 해결책을 이어 붙였어요", draft_log_id: q.id };
});
on("POST", "/definitions/:id/cards", (m, b, db, uid) => {
  const d = own(db.defs, uid, +m[1], "풀 문제");
  const versions = db.oneLine.filter((c) => c.definition_id === d.id);
  let source = "user";
  if (b.draft_log_id) source = db.questions.find((q) => q.id === b.draft_log_id)?.raw_output?.sentence === b.sentence.trim() ? "ai" : "edited";
  const c = { id: id(db), user_id: uid, definition_id: d.id, sentence: b.sentence.trim(), solution_ids: b.solution_ids, style: b.style ?? null, version: versions.length + 1, source, created_at: now() };
  db.oneLine.push(c);
  return c;
});
on("GET", "/definitions/:id/cards", (m, _b, db, uid) => (own(db.defs, uid, +m[1], "풀 문제"), db.oneLine.filter((c) => c.definition_id === +m[1]).sort((a, b) => b.version - a.version)));
on("GET", "/one-line-cards", (_m, _b, db, uid) => {
  const latest = new Map<number, Json>();
  db.oneLine.filter((c) => c.user_id === uid).sort((a, b) => b.version - a.version).forEach((c) => latest.has(c.definition_id) || latest.set(c.definition_id, c));
  return [...latest.values()].sort((a, b) => b.id - a.id);
});

// 정보 피드
on("GET", "/feed", (_m, _b, db) => db.feed.map(feedOut));
on("GET", "/definitions/:id/feed", (m, _b, db, uid) => {
  const d = own(db.defs, uid, +m[1], "풀 문제");
  // 서버와 같은 질의(누구·필요·인사이트)에 묶음의 원래 불편함 카드도 더한다.
  // 체험판의 간이 임베딩은 실제 e5보다 약해서, 원문 없이 비교하면 엉뚱한 사례가 위로 온다.
  const cl = db.clusters.find((c) => c.id === d.cluster_id);
  const raw = (cl?.card_ids ?? []).map((cid: number) => db.cards.find((c) => c.id === cid)?.text ?? "").join(" ");
  const v = embed(`${d.who} ${d.need}. ${d.insight} ${raw}`);
  const found = db.feed.map((f) => ({ item: f, similarity: +cos(f.embedding, v).toFixed(4) })).sort((a, b) => b.similarity - a.similarity).slice(0, 3);
  found.forEach((f) => db.reactions.push({ user_id: uid, feed_item_id: f.item.id, action: "shown", context_id: d.id }));
  return found.map((f) => ({ item: feedOut(f.item), similarity: f.similarity }));
});
on("POST", "/feed/:id/reaction", (m, b, db, uid) => {
  if (!db.feed.some((f) => f.id === +m[1])) throw notFound("사례");
  db.reactions.push({ user_id: uid, feed_item_id: +m[1], action: b.action, context_id: b.context_id ?? null });
});

// Discover 현장 미션 (AI 없음)
const missionOut = (x: Json) => { const { user_id, ...r } = x; return r; }; // eslint-disable-line @typescript-eslint/no-unused-vars
on("GET", "/missions/open", (_m, _b, db, uid) =>
  db.missions
    .filter((x) => x.user_id === uid && x.status === "todo")
    .map((x) => ({ mission: missionOut(x), idea_text: db.ideas.find((i) => i.id === x.idea_id)?.raw_text ?? "" })),
);
on("GET", "/ideas/:id/missions", (m, _b, db, uid) => {
  const i = own(db.ideas, uid, +m[1], "기록");
  return db.missions.filter((x) => x.idea_id === i.id).map(missionOut);
});
on("POST", "/ideas/:id/missions", (m, b, db, uid) => {
  const i = growingIdea(db, uid, +m[1]);
  const x = {
    id: id(db), idea_id: i.id, user_id: uid, kind: b.kind, text: b.text.trim(), question_log_id: b.question_log_id ?? null,
    status: "todo", result: null, card_id: null, done_at: null, created_at: now(),
  };
  db.missions.push(x);
  return missionOut(x);
});
on("PATCH", "/missions/:id", (m, b, db, uid) => {
  const x = own(db.missions, uid, +m[1], "미션");
  if (b.text !== undefined) x.text = b.text.trim();
  if (b.result !== undefined) x.result = b.result.trim() || null;
  if (b.status !== undefined) {
    if (b.status === "done" && !(x.result ?? "").trim()) throw new DemoError(400, "해 보고 알게 된 것을 먼저 적어 주세요");
    x.status = b.status;
    x.done_at = b.status === "done" ? now() : null;
  }
  if (x.status === "done" && !x.card_id && x.result) {
    const c = newCard(db, uid, x.idea_id, x.result);
    c.lens = "verify";
    x.card_id = c.id;
  }
  return missionOut(x);
});

// Deliver 가장 작은 테스트 (AI 없음)
const testOut = (t: Json) => { const { user_id, ...r } = t; return r; }; // eslint-disable-line @typescript-eslint/no-unused-vars
on("GET", "/tests/due", (_m, _b, db, uid) => {
  const t0 = Date.now();
  return db.tests
    .filter((t) => t.user_id === uid && !t.decision && new Date(t.due_at).getTime() <= t0)
    .sort((a, b) => a.due_at.localeCompare(b.due_at))
    .map((t) => {
      const s = db.solutions.find((x) => x.id === t.solution_id);
      const d = db.defs.find((x) => x.id === s?.definition_id);
      const c = db.clusters.find((x) => x.id === d?.cluster_id);
      const i = db.ideas.find((x) => x.id === c?.idea_id);
      return { test: testOut(t), solution_text: s?.text ?? "", definition_id: d?.id ?? 0, idea_id: i?.id ?? null, idea_text: i?.raw_text ?? null };
    });
});
on("GET", "/solutions/:id/tests", (m, _b, db, uid) => {
  const s = own(db.solutions, uid, +m[1], "해결책");
  return db.tests.filter((t) => t.solution_id === s.id).map(testOut);
});
on("POST", "/solutions/:id/tests", (m, b, db, uid) => {
  const s = own(db.solutions, uid, +m[1], "해결책");
  const days = b.check_after_days ?? 7;
  const t = {
    id: id(db), solution_id: s.id, user_id: uid, hypothesis: b.hypothesis.trim(), action: b.action.trim(), audience: b.audience?.trim() || null,
    success_criterion: b.success_criterion.trim(), on_fail: b.on_fail,
    due_at: new Date(Date.now() + days * 86400000).toISOString(),
    result: null, learned: null, met: null, quote: null, decision: null, decided_at: null, created_at: now(),
  };
  db.tests.push(t);
  return testOut(t);
});
on("PATCH", "/tests/:id", (m, b, db, uid) => {
  const t = own(db.tests, uid, +m[1], "테스트");
  for (const k of ["hypothesis", "action", "success_criterion", "on_fail"]) if (b[k] !== undefined && b[k] !== null) t[k] = typeof b[k] === "string" ? b[k].trim() : b[k];
  if (b.met) t.met = b.met;
  for (const k of ["result", "learned", "quote", "audience"]) if (b[k] !== undefined && b[k] !== null) t[k] = b[k].trim() || null;
  if (b.decision) {
    if (!(t.result ?? "").trim()) throw new DemoError(400, "결과를 먼저 적어 주세요");
    t.decision = b.decision;
    t.decided_at = now();
  }
  return testOut(t);
});

// 리워드 · AI 이야기 정리 (체험판은 AI 대신 적은 내용을 이어 붙인다)
const balanceOf = (db: DB, uid: number) => db.rewards.filter((r) => r.user_id === uid).reduce((a, r) => a + r.delta, 0);
on("GET", "/rewards", (_m, _b, db, uid) => ({ balance: balanceOf(db, uid), story_cost: REWARD.story_cost, per_idea: REWARD.per_idea, idea_daily_max: REWARD.idea_daily_max, new_area: REWARD.new_area, new_area_daily_max: REWARD.new_area_daily_max }));
on("POST", "/definitions/:id/story", (m, _b, db, uid) => {
  const d = own(db.defs, uid, +m[1], "풀 문제");
  const have = balanceOf(db, uid);
  if (have < REWARD.story_cost) throw new DemoError(402, { code: "not_enough_reward", message: `리워드가 부족해요 (보유 ${have} / 필요 ${REWARD.story_cost})` });
  const sols = solsOf(db, d.id);
  const ts = db.tests.filter((t) => sols.some((x) => x.id === t.solution_id));
  const t = ts[ts.length - 1];
  const card = db.oneLine.filter((c) => c.definition_id === d.id).sort((a, b) => b.version - a.version)[0];
  let text = `${d.who}는 ${d.need}을(를) 원하지만, ${d.insight} 그래서 "${d.hmw_text}"라는 질문에서 출발해 ${sols[0]?.text ?? "해결책"}을(를) 떠올렸다.`;
  text += t ? ` ${t.audience === "혼자 확인" ? "혼자서" : `${t.audience ?? "사람들"}에게`} ${t.action}을(를) 해 보니 ${t.result ?? "아직 결과 전"}${t.learned ? `였고, ${t.learned}는 것을 알게 됐다.` : "."}` : " 아직 시험 전이다.";
  if (card) text += ` 한 문장으로는 "${card.sentence}".`;
  text = `(체험판 정리) ${text}`.slice(0, 300);
  const q = newQuestion(db, uid, "story", "definition", d.id, "", { text });
  q.question_text = "";
  db.rewards.push({ user_id: uid, delta: -REWARD.story_cost, reason: "story", created_at: now() });
  return { text, balance: balanceOf(db, uid), log_id: q.id };
});

// ---------------- 진입점 ----------------
export function demoLogin(nickname: string) {
  const db = load();
  let u = db.users.find((x) => x.nickname === nickname);
  if (!u) db.users.push((u = { id: id(db), nickname }));
  save();
  return { token: `demo.${u.id}`, user_id: u.id, nickname: u.nickname };
}

/** 체험판 전용: 오늘 질문 한도를 30개 더 늘린다 */
export function demoExtendLimit() {
  const db = load();
  const today = new Date().toDateString();
  db.extraLimit = { [today]: (db.extraLimit?.[today] ?? 0) + DAILY_LIMIT };
  save();
}

export function demoReset() {
  mem = fresh();
  try {
    localStorage.removeItem(KEY);
  } catch {
    /* 무시 */
  }
}

export async function demoReq<T>(method: string, path: string, body: unknown, token: string | null): Promise<T> {
  await new Promise((r) => setTimeout(r, 180)); // 신선이 생각하는 시간
  const db = load();
  if (path === "/auth/login") {
    const b = body as Json;
    if (!b.consent_ai_transfer) throw new DemoError(400, "동의가 필요해요");
    return demoLogin(b.nickname.trim()) as T;
  }
  const uid = token?.startsWith("demo.") ? Number(token.slice(5)) : NaN;
  if (!db.users.some((u) => u.id === uid)) throw new DemoError(401, "로그인이 필요해요");
  query = new URLSearchParams(path.split("?")[1] ?? "");
  for (const [m, re, h] of routes) {
    if (m !== method) continue;
    const match = path.match(re);
    if (match) {
      const res = h(match, body, db, uid);
      save();
      return (res === undefined ? undefined : JSON.parse(JSON.stringify(res))) as T;
    }
  }
  throw new DemoError(404, `데모에 없는 경로: ${method} ${path}`);
}

export { DemoError };
