import { useEffect, useState } from "react";
import { api, ApiError } from "../api";
import type { Idea, MapFocus, MindmapSummary } from "../types";
import ImportText from "../components/ImportText";
import MindmapView from "./MindmapView";
import { foldDeep, foldedKey } from "../mapfold";
import { saveNow } from "../resume";

/** 마인드맵 탭: 더블 다이아몬드에 들어가기 전에 생각을 넓게 펼치는 곳. 직접 만들거나 메모·녹음·대화 문서·손글씨로 만든다. */
export default function Mindmaps({
  openId,
  onOpen,
  onStart,
  onRecord,
}: {
  openId: number | null;
  onOpen: (id: number | null) => void;
  onStart: (idea: Idea) => void;
  onRecord: () => void;
}) {
  const [maps, setMaps] = useState<MindmapSummary[] | null>(null);
  const [topic, setTopic] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (openId === null) api.mindmaps().then(setMaps);
  }, [openId]);

  if (openId !== null)
    return (
      <>
        {notice && (
          <p className="small muted" role="status">
            {notice}
          </p>
        )}
        <MindmapView key={openId} id={openId} onBack={() => (setNotice(""), onOpen(null))} onStart={onStart} onRecord={onRecord} />
      </>
    );

  async function run(label: string, make: () => Promise<{ id: number; notice?: string | null }>): Promise<boolean> {
    setBusy(label);
    setError("");
    try {
      const made = await make();
      setNotice(made.notice ?? "");
      onOpen(made.id);
      setBusy(null); // 목록으로 돌아왔을 때 이 안내가 남아 있지 않게
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "만들지 못했어요. 잠시 뒤 다시 해 주세요.");
      setBusy(null);
      return false;
    }
  }

  const fromText = (text: string, name: string | undefined, useAi: boolean, spoken: boolean, focuses: MapFocus[], focus: MapFocus | undefined) =>
    run("글을 읽고 가지를 나누는 중이에요. 길면 1분쯤 걸려요.", async () => {
      const made = await api.mindmapFromText(text, name, useAi, spoken, focuses, focus);
      saveNow(foldedKey(made.id), foldDeep(made.nodes, focus?.label));
      return made;
    });

  if (busy)
    return (
      <div className="focus">
        <p className="muted">{busy}</p>
      </div>
    );

  return (
    <section>
      <h3>직접 펼치기</h3>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          if (topic.trim()) run("마인드맵을 여는 중…", () => api.createMindmap({ text: topic.trim() }));
        }}
      >
        <input value={topic} maxLength={200} aria-label="중심 주제" placeholder="중심 주제 (예: 동네 빵집)" onChange={(e) => setTopic(e.target.value)} />
        <button className="primary" disabled={!topic.trim()}>
          펼치기
        </button>
      </form>

      <h3>메모·녹음·대화로 만들기</h3>
      <div className="map-import">
        <ImportText onText={fromText} />
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {maps && maps.length > 0 && (
        <>
          <h3>내 마인드맵</h3>
          {maps.map((m) => (
            <button key={m.id} className="def-item journey-item" onClick={() => onOpen(m.id)}>
              <strong>{m.title}</strong>
              <span className="small muted">
                가지 {m.node_count - 1}개{m.origin === "file" ? " · 대화·글에서 만듦" : ""}
              </span>
            </button>
          ))}
        </>
      )}
    </section>
  );
}
