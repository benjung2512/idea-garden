import { useEffect, useState } from "react";

/**
 * 이어 키우기: 어느 단계·어느 화면까지 갔는지, 아직 저장 버튼을 누르기 전에 적은 칸까지 이 기기에 남긴다.
 * 답 자체(카드·해결책·테스트 등)는 서버에 저장되고, 여기에는 "어디에 있었는지"와 쓰다 만 칸만 둔다.
 */
const PREFIX = "idea-garden-resume:";

export function loadSaved<T>(key: string): T | undefined {
  try {
    const raw = localStorage.getItem(PREFIX + key);
    return raw === null ? undefined : (JSON.parse(raw) as T);
  } catch {
    return undefined;
  }
}

export function saveNow(key: string, value: unknown) {
  try {
    if (value === undefined) localStorage.removeItem(PREFIX + key);
    else localStorage.setItem(PREFIX + key, JSON.stringify(value));
  } catch {
    /* 저장이 안 되는 환경이면 이번 화면에서만 */
  }
}

/** 저장해 둔 값이 있는지 (없으면 화면이 원래 규칙대로 첫 화면을 고른다) */
export function hasSaved(key: string): boolean {
  return loadSaved(key) !== undefined;
}

/** useState와 같지만 값이 바뀔 때마다 기기에 남기고, 다시 열면 그 값으로 시작한다. */
export function useSaved<T>(key: string, initial: T | (() => T)) {
  const [value, setValue] = useState<T>(() => {
    const saved = loadSaved<T>(key);
    if (saved !== undefined) return saved;
    return typeof initial === "function" ? (initial as () => T)() : initial;
  });
  useEffect(() => {
    saveNow(key, value);
  }, [key, value]);
  return [value, setValue] as const;
}

/** 나가기·처음부터: 이 기기에 남긴 진행 위치를 모두 지운다 */
export function clearSaved() {
  try {
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const k = localStorage.key(i);
      if (k?.startsWith(PREFIX)) localStorage.removeItem(k);
    }
  } catch {
    /* 무시 */
  }
}
