// 백엔드 schemas.py와 맞춘 타입
export interface Card {
  id: number;
  idea_id: number | null;
  text: string;
  is_solution_form: boolean | null;
  reverted_from: string | null;
  lens?: Lens | null;
  /** "memo"면 단계를 하다 자유롭게 적은 생각 메모 (stage = 적은 단계) */
  source: string;
  stage?: Stage;
  created_at: string;
  /** 방금 적은 카드가 평소 내 생각과 다른 영역이라 받은 리워드 (카드 추가 응답에서만) */
  new_area_reward?: number;
}

/** Discover 질문 갈래: 더블 다이아몬드 발견 단계의 리서치 활동 다섯 가지 */
export type Lens = "assumption" | "who" | "context" | "workaround" | "verify";
export const LENSES: { key: Lens; label: string; hint: string }[] = [
  { key: "assumption", label: "가정 꺼내기", hint: "당연하다고 믿는 것" },
  { key: "who", label: "누가 겪나", hint: "나 말고 얽힌 사람" },
  { key: "context", label: "언제·어디서", hint: "하루 속 장면" },
  { key: "workaround", label: "어떻게 버티나", hint: "지금의 우회 방법" },
  { key: "verify", label: "확인할 일", hint: "물어보고 지켜볼 것" },
];
export const LENS_KO = Object.fromEntries(LENSES.map((l) => [l.key, l.label])) as Record<Lens, string>;

export interface Question {
  id: number;
  stage: string;
  question_type: string;
  target_type: string;
  target_id: number;
  question_text: string;
  reason_text: string | null;
  raw_output: Record<string, unknown> | null;
  model_provider: string;
  answer_text: string | null;
  feedback: "like" | "dislike" | "skip" | null;
  created_at: string;
}

/** 메인 기록. growing_since가 있으면 더블 다이아몬드로 키우는 중 */
export interface Idea {
  id: number;
  raw_text: string;
  growing_since: string | null;
  card_count: number;
  cluster_count: number;
  definition_count: number;
  /** 다른 주제를 키우다 "방금 떠오른 아이디어"로 적은 기록이면 그 주제와 단계 */
  origin_idea_id?: number | null;
  origin_stage?: Stage | null;
  origin_text?: string | null;
  /** 이 기록을 중심에 둔 마인드맵과 그 가지 수 */
  map_id?: number | null;
  map_branches?: number;
  /** 추천을 모으고 고르는 짧은 길로 키우는 주제인가 */
  quick?: boolean;
  /** 문제가 흐린 회의 안건에서 왔으면 그 안건 */
  from_item?: number | null;
  created_at: string;
}

export type QuickStep = "pain" | "problem" | "ideas" | "solution" | "next";
/** 여러 개를 마인드맵에 모으는 단계. 나머지는 하나로 좁히는 단계 */
export type QuickGather = "pain" | "ideas";
/** on: 골라 쓰는 가지, head: 비슷한 생각을 묶은 제목, under: 달린 제목의 번호 */
export interface QuickBranch {
  id: number;
  text: string;
  on: boolean;
  head: boolean;
  under: number | null;
}
/** 정한 결론을 작게 시험해 볼까. why가 비면 권하지 않는다 */
export interface Trial {
  why: string;
  tries: string[];
}
/** 짧은 길: 넓히고 좁히며 결론까지. now가 null이면 결론까지 왔다 */
export interface Quick {
  steps: {
    key: QuickStep;
    used: boolean;
    asked: boolean;
    pick: { text: string; why: string; stale: boolean } | null;
    options: { text: string; why: string; angle: string }[];
  }[];
  branches: Record<QuickGather, QuickBranch[]>;
  map_id: number | null;
  cards: Card[];
  deck: number;
  now: QuickStep | null;
  auto: boolean;
  meeting_id: number | null;
  mission_id: number | null;
}

export type Stage = "discover" | "define" | "develop" | "deliver";
export const STAGE_KO: Record<Stage, string> = {
  discover: "문제 찾기",
  define: "문제 정하기",
  develop: "아이디어 만들기",
  deliver: "아이디어 확인하기",
};

export interface Cluster {
  id: number;
  idea_id: number | null;
  name: string;
  statement: string | null;
  card_ids: number[];
  created_at: string;
}

export interface Hint {
  card: Card;
  similarity: number;
}

export interface FiveWhys {
  done: boolean;
  depth: number;
  question: Question | null;
  history: Question[];
}

/** 5 Whys 답 살피기 결과: 막힌 답(stuck) / 본성·사회 구조 수준 답(bedrock) */
export interface WhysSignal {
  kind: "stuck" | "bedrock";
  reason: "unknown" | "short" | "repeat" | "nature" | "society";
  candidate: string | null; // bedrock: 바로 윗단계 답 (원인 후보)
  similar_to: string | null; // repeat: 겹치는 앞 답
}

export interface EvalRow {
  criterion: string;
  label: string;
  user_score: number | null;
  ai_score: number | null;
  ai_reason: string | null;
}

export interface Definition {
  id: number;
  cluster_id: number;
  who: string;
  need: string;
  insight: string;
  hmw_text: string;
  version: number;
  source: string;
  created_at: string;
}

export interface DefinitionDraft {
  who: string;
  need: string;
  insight: string;
  hmw_text: string;
  draft_log_id: number | null;
}

export interface Solution {
  id: number;
  definition_id: number;
  text: string;
  scamper_type: string | null;
  question_log_id: number | null;
  group_id: number | null;
  source: string;
  created_at: string;
}

export interface Assumption {
  text: string;
  checked: boolean;
  source: "ai" | "user";
}

export interface Score {
  solution_id: number;
  new: number | null;
  useful: number | null;
  feasible: number | null;
  total: number | null;
  assumptions: Assumption[];
}

export interface OneLineCard {
  id: number;
  definition_id: number;
  sentence: string;
  solution_ids: number[];
  style: { theme?: string; emoji?: string } | null;
  version: number;
  source: string;
  created_at: string;
}

export const SCAMPER_KO: Record<string, string> = {
  substitute: "대체하기",
  combine: "결합하기",
  adapt: "적용하기",
  modify: "바꾸기",
  put_to_other_use: "다른 용도",
  eliminate: "없애기",
  reverse: "뒤집기",
  concrete_name: "실제 이름으로",
  concrete_partner: "손잡을 곳",
  concrete_channel: "전달 경로",
};

/** Discover 현장 미션: 앱 밖에서 해야 하는 확인 활동 */
export type MissionKind = "ask" | "search" | "observe" | "try";
export interface Mission {
  id: number;
  idea_id: number;
  kind: MissionKind;
  text: string;
  question_log_id: number | null;
  status: "todo" | "done" | "dropped";
  result: string | null;
  card_id: number | null;
  done_at: string | null;
  created_at: string;
}

/** Deliver 가장 작은 테스트 */
export type FailStage = "discover" | "define" | "develop";
export interface SolutionTest {
  id: number;
  solution_id: number;
  hypothesis: string;
  action: string;
  /** 누구에게, 몇 명 (성공 기준의 분모) */
  audience: string | null;
  success_criterion: string;
  on_fail: FailStage;
  due_at: string;
  result: string | null;
  learned: string | null;
  /** 기준과 비교해 사용자가 고른 것 */
  met: "yes" | "no" | "unclear" | null;
  /** 기억에 남는 반응·말 한마디 */
  quote: string | null;
  decision: "keep" | "modify" | "drop" | null;
  decided_at: string | null;
  created_at: string;
}
export interface DueTest {
  test: SolutionTest;
  solution_text: string;
  definition_id: number;
  idea_id: number | null;
  idea_text: string | null;
}

export interface FeedItem {
  id: number;
  title: string;
  problem: string;
  solution: string;
  tags: string[];
  source_url: string | null;
  is_mock: boolean;
}

/** 마인드맵 가지. source: user(앱에서 씀) | me(대화에서 내가 한 말) | ai(대화에서 AI가 한 말) | file(그 밖의 글) */
/** 마지막 위계의 가지를 눌렀을 때 보여 줄 세부 내용. 위쪽 가지는 null */
export interface NodeDetail {
  core: string | null;
  points: string[];
  /** 바탕이 된 원문 한 마디 */
  quote: string | null;
}
export interface MapNode {
  id: number;
  parent_id: number | null;
  text: string;
  note: string | null;
  detail: NodeDetail | null;
  source: "user" | "me" | "ai" | "file";
  idea_id: number | null;
  card_id: number | null;
}
/** 만들기 전에 고르는 중점. ids는 거기에 드는 큰 가지들 */
export interface MapFocus {
  label: string;
  about: string | null;
  ids: string[];
}
/** 풀 문제 문장 후보 */
export interface MapProblem {
  hmw: string;
  who: string | null;
}
export interface MapProblems {
  /** 고른 생각이 어떤 내용인지 한두 문장 */
  about: string | null;
  problems: MapProblem[];
  needs_ok: boolean;
}
export interface MindmapSummary {
  id: number;
  title: string;
  origin: "user" | "file";
  node_count: number;
  created_at: string;
}
export interface Mindmap extends MindmapSummary {
  file_name: string | null;
  nodes: MapNode[];
  /** 되돌리기를 누르면 취소될 일 */
  undo: "add" | "edit" | "move" | "delete" | null;
  /** AI가 아직 세부 내용을 정리하지 않은 가지가 있다 */
  details_todo: boolean;
  /** 글로 만들 때 한 번: AI가 키워드를 못 붙였을 때의 안내 */
  notice?: string | null;
}

/** 주제가 시작된 마인드맵 */
export interface IdeaMap {
  map: Mindmap;
  node_id: number;
  /** 맵으로 되돌리지 않는 가지 (카드를 고쳤거나 묶었음) */
  locked: number[];
}

/** 이 서버가 읽을 수 있는 파일 종류 (글·문서는 늘 된다) */
export interface ExtractOptions {
  audio: boolean;
  handwriting: boolean;
}

/** 파일 → 글 작업 */
export interface ExtractJob {
  id: string;
  kind: "text" | "document" | "audio" | "handwriting";
  file_name: string;
  status: "waiting" | "running" | "done" | "failed";
  progress: number;
  text: string | null;
  unsure: string[];
  note: string | null;
  error: string | null;
}

// ---------------- 회의 ----------------
export type ItemKind = "decided" | "open" | "assumption" | "todo" | "idea";
/** 못 정한 것에 AI가 낸 추천: 고르면 정한 것(decide)이나 할 일(do)이 된다 */
export interface ItemOption {
  kind: "decide" | "do";
  text: string;
  why: string;
}
/** 문제를 모름 | 방법이 없음 | 나온 답 가운데 못 고름 | 알아봐야 함 | 사람끼리 더 맞춰야 함 */
export type ItemWay = "problem" | "ideas" | "choose" | "think" | "info" | "talk";
/** 안건 화면에서 펼치는 유형. 문제가 흐린 안건은 첫 번째 다이아의 질문으로 간다 */
export type BoardWay = Exclude<ItemWay, "problem">;
export interface MeetingItem {
  id: number;
  kind: ItemKind;
  text: string;
  /** 회의에서 실제로 한 말 */
  quote: string | null;
  who: string | null;
  due_on: string | null;
  status: "new" | "ok" | "dropped" | "checked" | "skipped" | "todo" | "growing" | "settled" | "carried" | "closed";
  source: "ai" | "user" | "carry";
  idea_id: number | null;
  from_item_id: number | null;
  /** 정한 것이면, 정하기 전에 못 정한 것으로 적혀 있던 글 */
  asked: string | null;
  options: ItemOption[];
  /** 못 정한 것의 상황. 이대로 맞는 화면을 바로 연다. 판단한 적이 없으면 null */
  route: { way: ItemWay; second: ItemWay | ""; why: string; next: string; choices: string[]; } | null;
  /** 알아낸 것이나 다음 회의에서 할 말 */
  line: string;
}
/** 카드를 보고 담은 것 */
export interface CardNote {
  id: number;
  text: string;
  /** 어느 카드를 보고 적었나 */
  card?: string;
}
export interface BoardNote extends CardNote {
  card: string;
  source: "user" | "ai";
}
/** 안건에 맞춘 질문 카드. example은 눌러서 담을 수 있는 예, fixed면 정해 둔 질문 그대로다 */
export interface Card {
  name: string;
  ask: string;
  example: string;
  fixed: boolean;
}
export interface Board {
  centre: string;
  choices: string[];
  notes: BoardNote[];
  line: string;
  cards: Card[];
  deck: number;
  /** 누르지 않아도 AI에게 도움을 받아도 되나 */
  auto: boolean;
}
export interface Todo {
  id: number;
  meeting_id: number;
  item_id: number | null;
  text: string;
  who: string | null;
  due_on: string | null;
  done_at: string | null;
}
/** reading: AI가 뒤에서 읽는 중 */
export type MeetingState = "reading" | "ready" | "failed";
export interface MeetingSummary {
  id: number;
  title: string;
  held_on: string;
  decided: number;
  open: number;
  todos_left: number;
  state: MeetingState;
}
export interface Meeting {
  id: number;
  title: string;
  held_on: string;
  people: string[];
  state: MeetingState;
  prev_id: number | null;
  mindmap_id: number | null;
  items: MeetingItem[];
  todos: Todo[];
  before: Leftovers | null;
  /** 아직 상황을 판단하지 않은 못 정한 것 */
  unread: number[];
}
/** 지난 회의에서 남은 것 (이어진 앞 회의 전부에서 모은다) */
export interface Leftovers {
  title: string;
  held_on: string;
  opens: { item: MeetingItem; meeting_title: string }[];
  todos: { todo: Todo; meeting_title: string }[];
  answered: { item_id: number; was: string; result: "decided" | "open" | "closed"; text: string }[];
}
/** 충전한 OpenAI 금액을 얼마나 썼나 */
export interface AiBudget {
  spent_usd: number;
  credit_usd: number;
  level: "ok" | "near" | "out";
}
export interface MeetingOptions {
  available: boolean;
  ai: boolean;
  budget: AiBudget;
}
