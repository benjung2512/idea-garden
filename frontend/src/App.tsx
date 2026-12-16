import { useEffect, useState } from "react";
import { api, auth, IS_DEMO } from "./api";
import Login from "./screens/Login";
import Discover from "./screens/Discover";
import Define from "./screens/Define";
import Grow from "./screens/Grow";

type Tab = "discover" | "define" | "grow";

export default function App() {
  const [nickname, setNickname] = useState<string | null>(null);
  const [checking, setChecking] = useState(!!auth.token);
  const [tab, setTab] = useState<Tab>("discover");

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
        {tab === "discover" && <Discover />}
        {tab === "define" && <Define onGoGrow={() => setTab("grow")} />}
        {tab === "grow" && <Grow />}
      </main>
      <nav className="tabs">
        <button className={tab === "discover" ? "on" : ""} onClick={() => setTab("discover")}>
          기록하기
        </button>
        <button className={tab === "define" ? "on" : ""} onClick={() => setTab("define")}>
          묶어 보기
        </button>
        <button className={tab === "grow" ? "on" : ""} onClick={() => setTab("grow")}>
          키우기
        </button>
      </nav>
    </div>
  );
}
