import { useEffect, useState } from "react";
import { api, auth, IS_DEMO } from "./api";
import Login from "./screens/Login";
import Notes from "./screens/Notes";
import Journeys from "./screens/Journeys";
import type { Idea } from "./types";

type Tab = "notes" | "grow";

export default function App() {
  const [nickname, setNickname] = useState<string | null>(null);
  const [checking, setChecking] = useState(!!auth.token);
  const [tab, setTab] = useState<Tab>("notes");
  const [growing, setGrowing] = useState<Idea | null>(null); // 키우기 탭에서 열어 둔 기록

  useEffect(() => {
    if (!auth.token) return;
    api
      .me()
      .then((m) => setNickname(m.nickname))
      .catch(() => auth.clear())
      .finally(() => setChecking(false));
  }, []);

  if (checking) return <div className="center muted">정원을 여는 중…</div>;
  if (!nickname) return <Login onLogin={setNickname} />;

  return (
    <div className="app">
      <header className="top">
        <span className="brand">🌱 아이디어 정원</span>
        <button
          className="link"
          onClick={async () => {
            auth.clear();
            if (IS_DEMO) (await import("./demo/mockApi")).demoReset(); // 체험판은 나갈 때 기록을 지운다
            setNickname(null);
          }}
        >
          {nickname} · {IS_DEMO ? "처음부터" : "나가기"}
        </button>
      </header>
      <main>
        {tab === "notes" && (
          <Notes
            onGrow={(idea) => {
              setGrowing(idea);
              setTab("grow");
            }}
          />
        )}
        {tab === "grow" && <Journeys key={growing?.id ?? 0} open={growing} onOpen={setGrowing} />}
      </main>
      <nav className="tabs">
        <button className={tab === "notes" ? "on" : ""} onClick={() => setTab("notes")}>
          기록하기
        </button>
        <button
          className={tab === "grow" ? "on" : ""}
          onClick={() => {
            if (tab === "grow") setGrowing(null); // 키우기 탭을 다시 누르면 목록으로
            setTab("grow");
          }}
        >
          키우기
        </button>
      </nav>
    </div>
  );
}
