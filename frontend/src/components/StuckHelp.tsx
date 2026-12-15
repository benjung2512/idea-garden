/** 막혔을 때 고를 수 있는 도구 하나. body는 고정 안내(AI 없음), onPick은 다른 화면·기능으로 이어 준다. */
export interface StuckTool {
  key: string;
  label: string;
  body?: string;
  onPick?: () => void;
}

/** 답 대신 "모르겠어요·막혀요" 같은 말을 쓰면 도구를 먼저 보여 준다 (나중엔 경량 모델이 판단). */
export const looksStuck = (t: string) => /^(음+\s*)?(잘\s*)?(모르겠|몰라|막혀|막혔|글쎄|생각이 안)/.test(t.trim());

/** 짐작이 섞인 답인지 (외부 확인 미션을 제안할지). 해석하지 않고 말투만 본다. */
export const looksGuess = (t: string) => /것 같|거 같|듯|아마|모르겠|추측|일걸|않을까|있을까/.test(t);
