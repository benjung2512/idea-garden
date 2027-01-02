import { useEffect, useState } from "react";
import { api, auth, IS_DEMO } from "./api";
import Login from "./screens/Login";
import Notes from "./screens/Notes";
import Journeys from "./screens/Journeys";
import Mindmaps from "./screens/Mindmaps";
import Meetings from "./screens/Meetings";
import SparkButton from "./components/SparkButton";
import { clearSaved, loadSaved } from "./resume";
import type { Idea, Stage } from "./types";

type Tab = "meet" | "notes" | "map" | "grow";

export default function App() {
  const [nickname, setNickname] = useState<string | null>(null);
  const [checking, setChecking] = useState(!!auth.token);
  const [tab, setTab] = useState<Tab>(() => (loadSaved("board-open") ? "meet" : "notes")); // 안건을 펼치다 찾으러 나갔다 왔으면 그 자리로
  const [growing, setGrowing] = useState<Idea | null>(null); // 키우기 탭에서 열어 둔 기록
  const [mapId, setMapId] = useState<number | null>(null); // 마인드맵 탭에서 연 맵. 기기에 남기지 않아 탭은 늘 첫 화면부터 연다
  const [meetId, setMeetId] = useState<number | null>(() => loadSaved<number>("board-open") ?? null); // 회의 탭에서 연 회의
  const [stage, setStage] = useState<Stage | null>(null); // 키우는 주제의 지금 단계 (떠오른 아이디어 출처)
  const [limitHit, setLimitHit] = useState(false); // 체험판: 하루 질문 한도에 닿음
  const [memoRev, setMemoRev] = useState(0); // 생각 메모가 바뀔 때마다 올려, 열린 단계의 카드를 다시 읽는다
  const [refresh, setRefresh] = useState(0); // 한도를 늘린 뒤 화면을 다시 불러오기

  useEffect(() => {
    if (!IS_DEMO) return;
    const on = () => setLimitHit(true);
    window.addEventListener("demo-daily-limit", on);
    return () => window.removeEventListener("demo-daily-limit", on);
  }, []);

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
        {/* 어느 화면에서든 로고를 누르면 홈(기록하기)으로. 진행 위치는 남아 있어 "이어서 키우기"로 돌아온다 */}
        <button
          className="brand"
          aria-label="홈으로"
          onClick={() => {
            setGrowing(null);
            setTab("notes");
            window.scrollTo({ top: 0 });
          }}
        >
          🌱 아이디어 정원
        </button>
        {/* 키우는 중이면 이 주제에 메모, 아니면 새 아이디어로 적는다. 단계가 바뀌어도 쓰던 글은 남는다 */}
        <SparkButton
          key={tab === "grow" ? growing?.id ?? 0 : 0}
          ideaId={tab === "grow" && stage ? growing?.id : undefined}
          stage={tab === "grow" ? stage ?? undefined : undefined}
          onMemo={() => setMemoRev((r) => r + 1)}
        />
        <button
          className="link"
          onClick={async () => {
            auth.clear();
            setMapId(null);
            setMeetId(null);
            clearSaved();
            if (IS_DEMO) (await import("./demo/mockApi")).demoReset(); // 체험판은 나갈 때 기록을 지운다
            setNickname(null);
          }}
        >
          <span className="top-name">{nickname} · </span>
          {IS_DEMO ? "처음부터" : "나가기"}
        </button>
      </header>
      {limitHit && (
        <div className="demo-limit">
          <span className="small">오늘 질문을 다 썼어요. 체험판이라 더 쓸 수 있어요.</span>
          <button
            className="primary"
            onClick={async () => {
              (await import("./demo/mockApi")).demoExtendLimit();
              setLimitHit(false);
              setRefresh((r) => r + 1);
            }}
          >
            30개 더 쓰기
          </button>
        </div>
      )}
      <main key={refresh}>
        {tab === "meet" && (
          <Meetings
            openId={meetId}
            onOpen={setMeetId}
            onStart={(idea) => {
              setGrowing(idea);
              setTab("grow");
              window.scrollTo({ top: 0 });
            }}
            onMap={(id) => {
              setMapId(id);
              setTab("map");
              window.scrollTo({ top: 0 });
            }}
          />
        )}
        {tab === "notes" && (
          <Notes
            onGrow={(idea) => {
              setGrowing(idea);
              setTab("grow");
            }}
            onMap={(id) => {
              setMapId(id);
              setTab("map");
            }}
          />
        )}
        {tab === "map" && (
          <Mindmaps
            openId={mapId}
            onOpen={setMapId}
            onStart={(idea) => {
              setGrowing(idea);
              setTab("grow");
              window.scrollTo({ top: 0 });
            }}
            onRecord={() => {
              setTab("notes");
              window.scrollTo({ top: 0 });
            }}
          />
        )}
        {tab === "grow" && <Journeys key={growing?.id ?? 0} open={growing} onOpen={setGrowing} onStage={setStage} memoRev={memoRev}
            onMap={(id) => {
              setMapId(id);
              setTab("map");
              window.scrollTo({ top: 0 });
            }}
            onMeeting={(id) => {
              setMeetId(id);
              setTab("meet");
              window.scrollTo({ top: 0 });
            }}
          />}
      </main>
      <nav className="tabs">
        <button
          className={tab === "meet" ? "on" : ""}
          onClick={() => {
            if (tab === "meet") setMeetId(null); // 다시 누르면 목록으로. 더블 다이아몬드에 다녀오면 보던 회의가 그대로 있다
            setTab("meet");
          }}
        >
          회의
        </button>
        <button className={tab === "notes" ? "on" : ""} onClick={() => setTab("notes")}>
          기록하기
        </button>
        <button
          className={tab === "map" ? "on" : ""}
          onClick={() => {
            setMapId(null); // 보던 맵이 있어도 첫 화면부터. 맵은 "내 마인드맵"에서 다시 연다
            setTab("map");
            window.scrollTo({ top: 0 });
          }}
        >
          마인드맵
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
