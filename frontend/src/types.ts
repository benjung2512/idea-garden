// 백엔드 schemas.py와 맞춘 타입
export interface Card {
  id: number;
  idea_id: number | null;
  text: string;
  is_solution_form: boolean | null;
  reverted_from: string | null;
  source: string;
  created_at: string;
}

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

export interface Cluster {
  id: number;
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
