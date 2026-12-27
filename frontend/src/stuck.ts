/** 막히는 순간별 고정 도구 문구 (AI 없음). 더블 다이아몬드 공부에서 정리한 표를 옮겼다. */
import type { StuckTool } from "./components/StuckHelp";

export const DISCOVER_TOOLS = (onMission: () => void): StuckTool[] => [
  {
    key: "scene",
    label: "최근 장면 하나 떠올리기",
    body: "마지막으로 이 일을 겪은 날을 떠올려 보세요. 언제, 어디서, 누구와, 무엇을 하던 중이었나요? 장면 하나만 적어도 충분해요.",
  },
  {
    key: "flip",
    label: "반대로 뒤집기",
    body: "지금 믿고 있는 것이 사실이 아니라면 어떨까요? 이 상황을 전혀 불편해하지 않는 사람을 떠올려 보세요.",
  },
  { key: "mission", label: "직접 겪은 적이 없어요 → 현장 미션", onPick: onMission },
];

export const DEFINE_TOOLS = (go: { whys: () => void; eval: () => void; draft: () => void }): StuckTool[] => [
  { key: "whys", label: "왜 문제인지 모르겠어요 → 5 Whys", onPick: go.whys },
  { key: "eval", label: "고르기 어려워요 → 평가 기준", onPick: go.eval },
  {
    key: "ladder",
    label: "풀 문제가 너무 넓거나 좁아요 → 왜/어떻게 사다리",
    body: "너무 좁으면(답이 이미 정해져 있으면) \"왜 그걸 원하지?\"라고 물어 한 칸 올라가요. 너무 넓으면(손댈 데가 없으면) \"그럼 어떻게?\"라고 물어 한 칸 내려가요.",
  },
  {
    key: "blank",
    label: "문장이 안 써져요 → 빈칸 하나씩",
    body: "누구 칸부터 채워 보세요. 그다음 그 사람이 원하는 것, 마지막에 그걸 막는 이유. \"원하는 것\"에는 앱이나 방법 말고 바라는 상태를 적어요.",
  },
  { key: "draft", label: "그래도 막혀요 → 신선의 초안 보기", onPick: go.draft },
];

/** 발전 단계에서 질문으로도 안 풀릴 때: SCAMPER 한 장, 비슷한 문제를 푼 사례 두 가지만 (2026-12-16 사용자 결정) */
export const DEVELOP_TOOLS = (onScamper: () => void, onSimilar: () => void): StuckTool[] => [
  { key: "scamper", label: "안 떠올라요 → SCAMPER 한 장 뽑기", onPick: onScamper },
  { key: "similar", label: "힌트가 필요해요 → 비슷한 문제를 푼 사례", onPick: onSimilar },
];

/**
 * 발전: 아직 해결책을 하나도 안 적고 막혔을 때의 "생각 넓히기" 질문. 조건을 바꿔 묻는다.
 * 보통은 서버가 문제 정의에 맞게 다시 쓴 질문(POST /definitions/{id}/widen)을 쓰고,
 * 이 고정 문구는 서버에서 받지 못했을 때만 쓴다 (backend/prompts/widen.yaml fixed_map과 같은 내용).
 */
export const WIDEN_QUESTIONS: string[] = [
  "돈이 하나도 없다면, 이 문제를 어떻게 풀 수 있을까요?",
  "앱 없이 사람 한 명이 직접 해 준다면 무엇을 해 줄까요?",
  "이 문제를 일부러 더 심하게 만들려면 어떻게 하면 될까요? 그걸 거꾸로 뒤집어 보세요.",
  "호텔, 게임, 편의점 중 하나라면 이 문제를 어떻게 풀고 있을까요?",
  "초등학생이 이 문제를 푼다면 어떤 방법을 낼까요?",
  "1분 안에 끝나야 한다면 무엇을 빼야 할까요?",
  "이 불편을 겪는 사람들이 서로 도울 수 있다면 어떤 모습일까요?",
  "이미 그 사람 곁에 있는 물건이나 장소 중 이 문제에 쓸 수 있는 건 무엇일까요?",
  "백만 명이 동시에 겪는다면, 어떤 방식이어야 할까요?",
  "이 문제를 풀어서 돈을 버는 쪽은 누구일 수 있을까요?",
];

export const DELIVER_TOOLS: StuckTool[] = [
  {
    key: "risky",
    label: "가정이 너무 많아요 → 가장 위험한 가정 하나",
    body: "이게 틀리면 해결책 전체가 무너지는 가정 하나만 고르세요. 나머지는 다음 테스트로 미뤄도 돼요.",
  },
  {
    key: "wizard",
    label: "할 일이 안 떠올라요 → 앱 없이 사람이 대신 해 보기",
    body: "앱을 만들기 전에 사람이 앱 흉내를 내 보세요. 예: 친구 3명에게 직접 추천해 주고 반응 보기, 종이에 화면을 그려 보여 주기, 커뮤니티에 글을 올려 반응 세기.",
  },
  {
    key: "number",
    label: "성공 기준을 못 정하겠어요 → 숫자로",
    body: "무엇 중 몇 개인지까지 정해요. 예: \"10명 중 5명 이상이 신청 폼에 이름을 적는다\". 말보다 행동(신청, 클릭, 결제)을 세면 더 믿을 만해요.",
  },
];

/** 현장 미션 틀: 앱 밖에서 하는 확인 활동. 사용자가 고쳐 써서 저장한다. */
export const MISSION_KINDS = [
  { key: "ask", label: "동료에게 묻기", emoji: "🗣️" },
  { key: "search", label: "검색해 보기", emoji: "🔎" },
  { key: "observe", label: "직접 지켜보기", emoji: "👀" },
] as const;

export function missionTemplate(kind: "ask" | "search" | "observe", topic: string, question?: string): string {
  const q = question?.trim();
  if (kind === "ask")
    return q
      ? `주변 사람 3명에게 물어보기: "${q}"`
      : `주변 사람 3명에게 물어보기: "${topic}" 같은 일을 겪어 본 적 있어요? 그때 어떻게 했어요?`;
  if (kind === "search")
    return `"${topic}" 관련 후기·커뮤니티 글·기사 3개를 찾아 읽고, 사람들이 실제로 쓴 말을 옮겨 적기`;
  return `이 일이 실제로 일어나는 곳에 가서 10분 동안 사람들이 어떻게 하는지 지켜보기`;
}
