import { IS_DEMO } from "./api";

const JUST_OPENED = 10_000;

/**
 * 폰에 저장된 앱 화면은 새 버전이 나와도 한 번은 예전 것이 열린다. 새 버전을 받으면
 * 막 연 참이면 바로 다시 열고, 쓰는 중이면(고르던 파일이나 적던 글이 사라지지 않게) 버튼만 띄운다.
 */
export function watchForUpdate() {
  if (IS_DEMO || !import.meta.env.PROD || !("serviceWorker" in navigator)) return;
  const hadOld = Boolean(navigator.serviceWorker.controller);
  navigator.serviceWorker.addEventListener(
    "controllerchange",
    () => {
      if (!hadOld) return; // 처음 설치
      if (performance.now() < JUST_OPENED) return location.reload();
      const button = document.createElement("button");
      button.className = "update-notice";
      button.textContent = "새 버전이 나왔어요. 눌러서 바꾸기";
      button.onclick = () => location.reload();
      document.body.append(button);
    },
    { once: true },
  );
  window.addEventListener("load", () => navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {}));
}
