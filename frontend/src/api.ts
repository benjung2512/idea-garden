import type {
  Assumption,
  Card,
  Cluster,
  Definition,
  DefinitionDraft,
  DueTest,
  FailStage,
  Mission,
  MissionKind,
  SolutionTest,
  Stage,
  EvalRow,
  ExtractJob,
  ExtractOptions,
  FeedItem,
  FiveWhys,
  WhysSignal,
  Idea,
  IdeaMap,
  Lens,
  MapFocus,
  MapProblems,
  Mindmap,
  MindmapSummary,
  Meeting,
  Board,
  BoardNote,
  BoardWay,
  ItemWay,
  MeetingItem,
  Leftovers,
  MeetingOptions,
  MeetingSummary,
  ItemKind,
  Todo,
  Trial,
  Hint,
  OneLineCard,
  Question,
  Quick,
  QuickGather,
  QuickStep,
  Score,
  Solution,
} from "./types";

const BASE = import.meta.env.VITE_API_BASE ?? "/api";
const TOKEN_KEY = "idea-garden-token";

/** 데모 빌드(npm run build:demo)에서는 서버 없이 브라우저 안의 가짜 API를 쓴다. */
export const IS_DEMO = import.meta.env.VITE_DEMO === "1";

// localStorage를 못 쓰는 환경(일부 미리보기·사파리 사생활 보호)에서도 돌아가도록 메모리로 대체
let memToken: string | null = null;
export const auth = {
  get token() {
    try {
      return localStorage.getItem(TOKEN_KEY);
    } catch {
      return memToken;
    }
  },
  set(token: string) {
    memToken = token;
    try {
      localStorage.setItem(TOKEN_KEY, token);
    } catch {
      /* 메모리에만 보관 */
    }
  },
  clear() {
    memToken = null;
    try {
      localStorage.removeItem(TOKEN_KEY);
    } catch {
      /* 무시 */
    }
  },
};

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (IS_DEMO) {
    const { demoReq, DemoError } = await import("./demo/mockApi");
    try {
      return await demoReq<T>(method, path, body, auth.token);
    } catch (err) {
      if (err instanceof DemoError) {
        if (err.status === 401) auth.clear();
        const d = err.detail as { message?: string; code?: string } | string;
        // 체험판: 하루 질문 한도에 닿으면 화면 위에 "30개 더 쓰기" 버튼을 띄운다 (App.tsx)
        if (typeof d === "object" && d?.code === "daily_limit") window.dispatchEvent(new Event("demo-daily-limit"));
        throw new ApiError(err.status, typeof d === "string" ? d : d?.message ?? "문제가 생겼어요.", typeof d === "object" ? d?.code : undefined);
      }
      throw err;
    }
  }
  const file = body instanceof Blob; // 파일은 감싸지 않고 그대로 올린다
  const headers: Record<string, string> = { "Content-Type": file ? "application/octet-stream" : "application/json" };
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: file ? body : body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data?.detail;
    const msg = typeof d === "string" ? d : d?.message ?? "문제가 생겼어요. 잠시 뒤 다시 해 주세요.";
    if (res.status === 401) auth.clear();
    throw new ApiError(res.status, msg, typeof d === "object" ? d?.code : undefined);
  }
  return data as T;
}

export interface RewardInfo {
  balance: number;
  story_cost: number;
  per_idea: number;
  idea_daily_max: number;
  /** 평소와 다른 영역의 카드 한 장에 쌓이는 양과 하루 횟수 */
  new_area: number;
  new_area_daily_max: number;
}

export const api = {
  login: (b: { invite_code: string; nickname: string; university?: string; consent_ai_transfer: boolean; consent_training: boolean }) =>
    req<{ token: string; user_id: number; nickname: string }>("POST", "/auth/login", b),
  me: () => req<{ nickname: string }>("GET", "/auth/me"),

  // 메인 기록 → 하나 골라 키우기
  ideas: (growing?: boolean) => req<Idea[]>("GET", `/ideas${growing === undefined ? "" : `?growing=${growing}`}`),
  idea: (id: number) => req<Idea>("GET", `/ideas/${id}`),
  createIdea: (raw_text: string, origin?: { origin_idea_id: number; origin_stage: Stage }) =>
    req<Idea>("POST", "/ideas", { raw_text, ...origin }),
  editIdea: (id: number, raw_text: string) => req<Idea>("PATCH", `/ideas/${id}`, { raw_text }),
  deleteIdea: (id: number) => req<void>("DELETE", `/ideas/${id}`),
  grow: (id: number) => req<Idea>("POST", `/ideas/${id}/grow`),
  quick: (ideaId: number) => req<Quick>("GET", `/ideas/${ideaId}/quick`),
  quickOptions: (ideaId: number, step: QuickStep, more = false) => req<Quick>("POST", `/ideas/${ideaId}/quick/${step}/options${more ? "?more=true" : ""}`),
  quickCards: (ideaId: number, asked: boolean) => req<Quick>("POST", `/ideas/${ideaId}/quick/ideas/cards${asked ? "?asked=true" : ""}`),
  quickAdd: (ideaId: number, step: QuickGather, text: string) => req<Quick>("POST", `/ideas/${ideaId}/quick/${step}/branches`, { text }),
  /** 막 적은 글을 마인드맵 가지로 */
  quickWrite: (ideaId: number, step: QuickGather, text: string) => req<Quick>("POST", `/ideas/${ideaId}/quick/${step}/write`, { text }),
  quickChoose: (ideaId: number, id: number, on: boolean) => req<Quick>("PATCH", `/ideas/${ideaId}/quick/pain/branches/${id}`, { on }),
  quickTrial: (ideaId: number, asked: boolean) => req<Trial>("POST", `/ideas/${ideaId}/quick/trial${asked ? "?asked=true" : ""}`),
  quickDrop: (ideaId: number, id: number) => req<Quick>("DELETE", `/ideas/${ideaId}/quick/ideas/branches/${id}`),
  quickPick: (ideaId: number, step: QuickStep, text = "") => req<Quick>("PUT", `/ideas/${ideaId}/quick/${step}`, { text }),
  /** 지금까지 고른 것을 카드·풀 문제·해결책으로 남긴다 (긴 길로 옮겨 가기 전에) */
  quickKeep: (ideaId: number) => req<Quick>("POST", `/ideas/${ideaId}/quick/keep`),

  // 파일 → 글 (녹음·손글씨·문서). 올리면 작업이 돌고, 끝날 때까지 상태를 묻는다
  extractOptions: () => req<ExtractOptions>("GET", "/extract/options"),
  extract: (file: Blob, name: string) => req<ExtractJob>("POST", `/extract?name=${encodeURIComponent(name)}`, file),
  extractStatus: (id: string) => req<ExtractJob>("GET", `/extract/${id}`),
  extractForget: (id: string) => req<void>("DELETE", `/extract/${id}`),

  // 마인드맵 (더블 다이아몬드 앞의 1차 발산)
  mindmaps: () => req<MindmapSummary[]>("GET", "/mindmaps"),
  mindmap: (id: number) => req<Mindmap>("GET", `/mindmaps/${id}`),
  createMindmap: (b: { text: string } | { idea_id: number }) => req<Mindmap>("POST", "/mindmaps", b),
  /** 글(다른 AI와의 대화 등)에서 자동으로 만들기 */
  /** 만들기 전에 고를 중점 몇 개 */
  mindmapFocuses: (text: string, file_name: string | undefined, use_ai: boolean, spoken: boolean) =>
    req<{ focuses: MapFocus[] }>("POST", "/mindmaps/focuses", { text, file_name, use_ai, spoken }),
  mindmapFromText: (text: string, file_name: string | undefined, use_ai: boolean, spoken: boolean, focuses: MapFocus[], focus?: MapFocus) =>
    req<Mindmap>("POST", "/mindmaps/from-text", { text, file_name, use_ai, spoken, focus: focus?.label, focuses }),
  deleteMindmap: (id: number) => req<void>("DELETE", `/mindmaps/${id}`),
  addNode: (id: number, parent_id: number, text: string) => req<Mindmap>("POST", `/mindmaps/${id}/nodes`, { parent_id, text }),
  editNode: (nodeId: number, b: { text?: string; parent_id?: number }) => req<Mindmap>("PATCH", `/mindmap-nodes/${nodeId}`, b),
  deleteNode: (nodeId: number) => req<Mindmap>("DELETE", `/mindmap-nodes/${nodeId}`),
  /** 가지마다 핵심 내용과 세부 아이디어를 AI로 정리한다. 맵 하나에 한 번 */
  fillDetails: (id: number) => req<Mindmap>("POST", `/mindmaps/${id}/details`),
  /** 가장 최근에 바꾼 것 하나를 되돌린다 */
  undoMindmap: (id: number) => req<Mindmap>("POST", `/mindmaps/${id}/undo`),
  /** 더블 다이아몬드로. to "develop"이면 첫 번째 다이아를 건너뛴다 */
  /** 이 주제가 시작된 마인드맵 (없으면 null) */
  ideaMap: (ideaId: number) => req<IdeaMap | null>("GET", `/ideas/${ideaId}/map`),
  /** 가져온 생각을 카드에서 덜어 내고 맵에만 둔다 */
  returnToMap: (ideaId: number, node_ids: number[]) => req<IdeaMap>("POST", `/ideas/${ideaId}/map/return`, { node_ids }),
  /** 기록하기 화면에 남기기 */
  recordMindmap: (id: number) => req<Idea>("POST", `/mindmaps/${id}/record`),
  /** 고른 주제 설명(about)과 "어떤 문제를 풀고 싶나요?"에 넣어 볼 문장. needs_ok면 외부 AI 없이 만든 맵이라 아직 보내지 않은 것 */
  mapProblems: (id: number, b: { node_id: number; keep_ids: number[]; use_ai?: boolean }) =>
    req<MapProblems>("POST", `/mindmaps/${id}/problems`, b),
  startFromMap: (id: number, b: { node_id: number; keep_ids: number[]; to: "discover" | "develop"; hmw_text?: string; who?: string }) =>
    req<{ idea: Idea; definition_id: number | null }>("POST", `/mindmaps/${id}/start`, b),

  // 회의: 항목 뽑기 → 결론 확인 → 가정 → 더블 다이아몬드 → 할 일
  meetingOptions: () => req<MeetingOptions>("GET", "/meetings/options"),
  meetings: () => req<MeetingSummary[]>("GET", "/meetings"),
  meeting: (id: number) => req<Meeting>("GET", `/meetings/${id}`),
  createMeeting: (b: { text: string; title?: string; held_on: string; people: string[]; told: boolean; spoken: boolean; use_ai: boolean; prev_id?: number }) =>
    req<Meeting>("POST", "/meetings", b),
  deleteMeeting: (id: number) => req<void>("DELETE", `/meetings/${id}`),
  meetingByHand: (id: number) => req<Meeting>("POST", `/meetings/${id}/by-hand`),
  leftovers: (id: number) => req<Leftovers>("GET", `/meetings/${id}/leftovers`),
  /** 지난 회의에서 못 정한 것에 답하기 */
  carry: (id: number, b: { item_id: number; to: "decided" | "open" | "closed"; text?: string; match_id?: number }) => req<Meeting>("POST", `/meetings/${id}/carry`, b),
  undoCarry: (itemId: number) => req<Meeting>("DELETE", `/meeting-items/${itemId}/carry`),
  addMeetingItem: (id: number, kind: ItemKind, text: string) => req<Meeting>("POST", `/meetings/${id}/items`, { kind, text }),
  editMeetingItem: (itemId: number, b: { kind?: ItemKind; text?: string; status?: "new" | "ok" | "dropped" | "checked" | "skipped"; way?: ItemWay }) =>
    req<Meeting>("PATCH", `/meeting-items/${itemId}`, b),
  /** 예전에 정리했거나 직접 적은 안건의 상황을 한 번에 판단한다 */
  judgeItems: (id: number) => req<Meeting>("POST", `/meetings/${id}/routes`),
  /** 안건 하나를 펼치는 공간 */
  board: (itemId: number, way: BoardWay) => req<Board>("GET", `/meeting-items/${itemId}/board/${way}`),
  boardCards: (itemId: number, way: BoardWay, asked: boolean) => req<Board>("POST", `/meeting-items/${itemId}/board/${way}/cards${asked ? "?asked=true" : ""}`),
  saveBoard: (itemId: number, way: BoardWay, notes: BoardNote[]) => req<void>("PUT", `/meeting-items/${itemId}/board/${way}`, { notes }),
  boardLine: (itemId: number, way: BoardWay) => req<{ line: string }>("POST", `/meeting-items/${itemId}/board/${way}/line`),
  itemTrial: (itemId: number, asked: boolean) => req<Trial>("POST", `/meeting-items/${itemId}/trial${asked ? "?asked=true" : ""}`),
  finishBoard: (itemId: number, way: BoardWay, line: string) => req<Meeting>("POST", `/meeting-items/${itemId}/board/${way}/done`, { line }),
  /** 풀 문제를 정하고 안건으로 돌아간다 */
  problemFound: (itemId: number) => req<Meeting>("POST", `/meeting-items/${itemId}/problem`),
  startMeetingItem: (itemId: number, b: { to: "discover" | "develop"; hmw_text?: string }) =>
    req<{ idea: Idea; definition_id: number | null }>("POST", `/meeting-items/${itemId}/start`, b),
  addTodo: (id: number, b: { text: string; who?: string | null; due_on?: string | null; item_id?: number }) => req<Meeting>("POST", `/meetings/${id}/todos`, b),
  editTodo: (todoId: number, b: { text?: string; who?: string | null; due_on?: string | null; done?: boolean }) => req<Todo>("PATCH", `/todos/${todoId}`, b),
  deleteTodo: (todoId: number) => req<void>("DELETE", `/todos/${todoId}`),
  openTodos: () => req<{ todo: Todo; meeting_title: string }[]>("GET", "/todos/open"),

  // Discover (키우는 주제 안에서 발산)
  cards: (ideaId: number) => req<Card[]>("GET", `/ideas/${ideaId}/cards`),
  addCard: (ideaId: number, text: string, from?: { lens?: Lens; question_log_id?: number }) =>
    req<Card>("POST", `/ideas/${ideaId}/cards`, { text, ...from }),
  addMemo: (ideaId: number, text: string, stage: Stage) => req<Card>("POST", `/ideas/${ideaId}/memos`, { text, stage }),
  discoverList: (ideaId: number) => req<Question[]>("GET", `/ideas/${ideaId}/discover`),
  discoverAsk: (ideaId: number, lens?: Lens) => req<Question>("POST", `/ideas/${ideaId}/discover`, lens ? { lens } : {}),
  /** 막힌 질문을 더 쉬운 질문으로 */
  unstick: (questionId: number) => req<Question>("POST", `/questions/${questionId}/unstick`),
  unstickField: (clusterId: number, b: { field: string; who: string; need: string; insight: string }) => req<Question>("POST", `/clusters/${clusterId}/unstick`, b),
  editCard: (id: number, text: string) => req<Card>("PATCH", `/cards/${id}`, { text }),
  deleteCard: (id: number) => req<void>("DELETE", `/cards/${id}`),
  cardQuestion: (id: number) => req<Question>("POST", `/cards/${id}/question`),
  cardQuestions: (id: number) => req<Question[]>("GET", `/cards/${id}/questions`),
  revertCard: (id: number, text: string) => req<Card>("POST", `/cards/${id}/revert`, { text }),

  // Discover 현장 미션 (AI 없음)
  missions: (ideaId: number) => req<Mission[]>("GET", `/ideas/${ideaId}/missions`),
  addMission: (ideaId: number, b: { kind: MissionKind; text: string; question_log_id?: number }) =>
    req<Mission>("POST", `/ideas/${ideaId}/missions`, b),
  editMission: (id: number, b: { text?: string; status?: Mission["status"]; result?: string }) =>
    req<Mission>("PATCH", `/missions/${id}`, b),
  openMissions: () => req<{ mission: Mission; idea_text: string }[]>("GET", "/missions/open"),

  // 질문 공통
  answer: (qid: number, answer_text: string) => req<Question>("POST", `/questions/${qid}/answer`, { answer_text }),
  feedback: (qid: number, feedback: "like" | "dislike" | "skip") =>
    req<Question>("POST", `/questions/${qid}/feedback`, { feedback }),

  // Define
  clusters: (ideaId: number) => req<Cluster[]>("GET", `/ideas/${ideaId}/clusters`),
  createCluster: (ideaId: number, name: string, statement?: string) =>
    req<Cluster>("POST", `/ideas/${ideaId}/clusters`, { name, statement: statement || null }),
  updateCluster: (id: number, b: { name?: string; statement?: string }) => req<Cluster>("PATCH", `/clusters/${id}`, b),
  deleteCluster: (id: number) => req<void>("DELETE", `/clusters/${id}`),
  addMember: (id: number, card_id: number, added_by: "user" | "hint" = "user") =>
    req<Cluster>("POST", `/clusters/${id}/members`, { card_id, added_by }),
  removeMember: (id: number, card_id: number) => req<Cluster>("DELETE", `/clusters/${id}/members/${card_id}`),
  hints: (id: number) => req<Hint[]>("GET", `/clusters/${id}/hints`),
  fiveWhys: (id: number) => req<FiveWhys>("GET", `/clusters/${id}/fivewhys`),
  /** angle "other": 지금 질문은 건너뛰고 같은 깊이에서 다른 쪽을 묻는다 */
  fiveWhysNext: (id: number, angle: "same" | "other" = "same") =>
    req<FiveWhys>("POST", `/clusters/${id}/fivewhys/next${angle === "other" ? "?angle=other" : ""}`),
  /** 답을 저장하기 전에 살피기 (경량, AI 한도에 세지 않음) */
  fiveWhysCheck: (id: number, answer_text: string) =>
    req<{ signal: WhysSignal | null }>("POST", `/clusters/${id}/fivewhys/check`, { answer_text }),

  // Define 나머지
  paradoxList: (id: number) => req<Question[]>("GET", `/clusters/${id}/paradox`),
  paradoxAsk: (id: number) => req<Question>("POST", `/clusters/${id}/paradox`),
  linkList: (ideaId: number) => req<Question[]>("GET", `/links?idea_id=${ideaId}`),
  linkAsk: (cluster_ids: number[]) => req<Question>("POST", "/links", { cluster_ids }),
  evaluation: (id: number) => req<EvalRow[]>("GET", `/clusters/${id}/evaluation`),
  setEvaluation: (id: number, scores: Record<string, number>) =>
    req<EvalRow[]>("PUT", `/clusters/${id}/evaluation`, { scores }),
  aiEvaluation: (id: number) => req<EvalRow[]>("POST", `/clusters/${id}/evaluation/ai`),
  definition: (id: number) => req<{ latest: Definition | null; versions: Definition[] }>("GET", `/clusters/${id}/definition`),
  definitionDraft: (id: number) => req<DefinitionDraft>("POST", `/clusters/${id}/definition/draft`),
  saveDefinition: (id: number, d: DefinitionDraft) => req<Definition>("POST", `/clusters/${id}/definition`, d),
  definitions: (ideaId?: number) => req<Definition[]>("GET", `/definitions${ideaId ? `?idea_id=${ideaId}` : ""}`),

  // Develop
  solutions: (did: number) => req<Solution[]>("GET", `/definitions/${did}/solutions`),
  addSolution: (did: number, text: string, question_log_id?: number, scamper_type?: string) =>
    req<Solution>("POST", `/definitions/${did}/solutions`, { text, question_log_id, scamper_type }),
  editSolution: (sid: number, text: string) => req<Solution>("PATCH", `/solutions/${sid}`, { text }),
  deleteSolution: (sid: number) => req<void>("DELETE", `/solutions/${sid}`),
  scamperList: (did: number) => req<Question[]>("GET", `/definitions/${did}/scamper`),
  /** 생각 넓히기 질문 10개 (문제 정의에 맞게 다시 쓴 것, 정의마다 한 번 만들고 저장) */
  widenQuestions: (did: number, more = false) => req<Question[]>("POST", `/definitions/${did}/widen${more ? "?more=true" : ""}`),
  scamperCards: (did: number, count = 4) => req<Question[]>("POST", `/definitions/${did}/scamper`, { count }),
  groupSolutions: (did: number) =>
    req<{ group_id: number; solutions: Solution[] }[]>("POST", `/definitions/${did}/solutions/group`),

  // Deliver
  scores: (did: number) => req<Score[]>("GET", `/definitions/${did}/scores`),
  setScore: (sid: number, b: { new?: number; useful?: number; feasible?: number; assumptions?: Assumption[] }) =>
    req<Score>("PUT", `/solutions/${sid}/score`, b),
  solutionTrial: (sid: number) => req<Trial>("POST", `/solutions/${sid}/trial`),
  aiAssumptions: (sid: number) => req<Score>("POST", `/solutions/${sid}/assumptions/ai`),
  cardDraft: (did: number, solution_ids: number[]) =>
    req<{ sentence: string; reason: string | null; draft_log_id: number | null }>("POST", `/definitions/${did}/cards/draft`, { solution_ids }),
  saveCard: (did: number, b: { sentence: string; solution_ids: number[]; style?: object; draft_log_id?: number | null }) =>
    req<OneLineCard>("POST", `/definitions/${did}/cards`, b),
  cardVersions: (did: number) => req<OneLineCard[]>("GET", `/definitions/${did}/cards`),
  gallery: () => req<OneLineCard[]>("GET", "/one-line-cards"),

  // Deliver 가장 작은 테스트 (AI 없음)
  tests: (sid: number) => req<SolutionTest[]>("GET", `/solutions/${sid}/tests`),
  addTest: (
    sid: number,
    b: { hypothesis: string; audience?: string; action: string; success_criterion: string; on_fail: FailStage; check_after_days: number },
  ) => req<SolutionTest>("POST", `/solutions/${sid}/tests`, b),
  editTest: (
    id: number,
    b: Partial<Pick<SolutionTest, "hypothesis" | "audience" | "action" | "success_criterion" | "on_fail" | "result" | "learned" | "met" | "quote" | "decision">>,
  ) => req<SolutionTest>("PATCH", `/tests/${id}`, b),
  dueTests: () => req<DueTest[]>("GET", "/tests/due"),

  // 리워드 · AI 이야기 정리 (리워드로만)
  rewards: () => req<RewardInfo>("GET", "/rewards"),
  story: (did: number) => req<{ text: string; balance: number; log_id: number }>("POST", `/definitions/${did}/story`),

  // 정보 피드 (목업)
  feed: (tag?: string) => req<FeedItem[]>("GET", `/feed${tag ? `?tag=${encodeURIComponent(tag)}` : ""}`),
  feedFor: (did: number) => req<{ item: FeedItem; similarity: number }[]>("GET", `/definitions/${did}/feed`),
  feedReact: (id: number, action: "open" | "helpful" | "not_helpful", context_type?: "definition" | "browse", context_id?: number) =>
    req<void>("POST", `/feed/${id}/reaction`, { action, context_type, context_id }),
};
