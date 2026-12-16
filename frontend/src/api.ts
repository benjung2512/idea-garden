import type { Card, Cluster, FiveWhys, Hint, Question } from "./types";

const BASE = import.meta.env.VITE_API_BASE ?? "/api";
const TOKEN_KEY = "idea-garden-token";

export const auth = {
  get token() {
    return localStorage.getItem(TOKEN_KEY);
  },
  set(token: string) {
    localStorage.setItem(TOKEN_KEY, token);
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
  },
};

export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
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

export const api = {
  login: (b: { invite_code: string; nickname: string; university?: string; consent_ai_transfer: boolean; consent_training: boolean }) =>
    req<{ token: string; user_id: number; nickname: string }>("POST", "/auth/login", b),
  me: () => req<{ nickname: string }>("GET", "/auth/me"),

  // Discover
  createIdea: (raw_text: string) => req<Card>("POST", "/ideas", { raw_text }),
  cards: () => req<Card[]>("GET", "/cards"),
  editCard: (id: number, text: string) => req<Card>("PATCH", `/cards/${id}`, { text }),
  deleteCard: (id: number) => req<void>("DELETE", `/cards/${id}`),
  cardQuestion: (id: number) => req<Question>("POST", `/cards/${id}/question`),
  cardQuestions: (id: number) => req<Question[]>("GET", `/cards/${id}/questions`),
  revertCard: (id: number, text: string) => req<Card>("POST", `/cards/${id}/revert`, { text }),

  // 질문 공통
  answer: (qid: number, answer_text: string) => req<Question>("POST", `/questions/${qid}/answer`, { answer_text }),
  feedback: (qid: number, feedback: "like" | "dislike" | "skip") =>
    req<Question>("POST", `/questions/${qid}/feedback`, { feedback }),

  // Define
  clusters: () => req<Cluster[]>("GET", "/clusters"),
  createCluster: (name: string) => req<Cluster>("POST", "/clusters", { name }),
  updateCluster: (id: number, b: { name?: string; statement?: string }) => req<Cluster>("PATCH", `/clusters/${id}`, b),
  deleteCluster: (id: number) => req<void>("DELETE", `/clusters/${id}`),
  addMember: (id: number, card_id: number, added_by: "user" | "hint" = "user") =>
    req<Cluster>("POST", `/clusters/${id}/members`, { card_id, added_by }),
  removeMember: (id: number, card_id: number) => req<Cluster>("DELETE", `/clusters/${id}/members/${card_id}`),
  hints: (id: number) => req<Hint[]>("GET", `/clusters/${id}/hints`),
  fiveWhys: (id: number) => req<FiveWhys>("GET", `/clusters/${id}/fivewhys`),
  fiveWhysNext: (id: number) => req<FiveWhys>("POST", `/clusters/${id}/fivewhys/next`),
};
