// 백엔드 schemas.py와 맞춘 타입
export interface Card {
  id: number;
  idea_id: number | null;
  text: string;
  is_solution_form: boolean | null;
  reverted_from: string | null;
  lens?: Lens | null;
  source: string;
  created_at: string;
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
  created_at: string;
}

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
};

export interface FeedItem {
  id: number;
  title: string;
  problem: string;
  solution: string;
  tags: string[];
  source_url: string | null;
  is_mock: boolean;
}
