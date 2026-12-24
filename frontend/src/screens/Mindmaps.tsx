import { useEffect, useRef, useState } from "react";
import { api, ApiError, IS_DEMO } from "../api";
import type { Idea, MindmapSummary } from "../types";
import MindmapView from "./MindmapView";

const MAX_CHARS = 100_000; // backend MINDMAP_TEXT_MAX

/** 텍스트 파일 읽기: UTF-8이 아니면 옛 윈도우 한글(CP949)로 다시 읽는다 */
async function readText(file: File): Promise<string> {
  const buf = await file.arrayBuffer();
  const head = new Uint8Array(buf.slice(0, 2));
  if (head[0] === 0xff && head[1] === 0xfe) return new TextDecoder("utf-16le").decode(buf);
  if (head[0] === 0xfe && head[1] === 0xff) return new TextDecoder("utf-16be").decode(buf);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(buf);
  } catch {
    return new TextDecoder("euc-kr").decode(buf);
  }
}

/** 마인드맵 탭: 더블 다이아몬드에 들어가기 전에 생각을 넓게 펼치는 곳. 직접 만들거나 대화 파일로 만든다. */
export default function Mindmaps({
  openId,
  onOpen,
  onStart,
}: {
  openId: number | null;
  onOpen: (id: number | null) => void;
  onStart: (idea: Idea) => void;
}) {
  const [maps, setMaps] = useState<MindmapSummary[] | null>(null);
  const [topic, setTopic] = useState("");
  const [pasting, setPasting] = useState(false);
  const [pasted, setPasted] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (openId === null) api.mindmaps().then(setMaps);
  }, [openId]);

  if (openId !== null) return <MindmapView key={openId} id={openId} onBack={() => onOpen(null)} onStart={onStart} />;

  async function run(label: string, make: () => Promise<{ id: number }>) {
    setBusy(label);
    setError("");
    try {
      onOpen((await make()).id);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "만들지 못했어요. 잠시 뒤 다시 해 주세요.");
      setBusy(null);
    }
  }

  function fromText(text: string, name?: string) {
    if (!text.trim()) return setError("글이 비어 있어요.");
    if (text.length > MAX_CHARS) return setError(`글이 너무 길어요. ${MAX_CHARS / 10000}만 자까지 넣을 수 있어요. 나눠서 넣어 주세요.`);
    run("글을 읽고 가지를 나누는 중이에요. 길면 1분쯤 걸려요.", () => api.mindmapFromText(text, name));
  }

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
        <input value={topic} maxLength={200} aria-label="가운데 둘 생각" placeholder="가운데 둘 생각 하나" onChange={(e) => setTopic(e.target.value)} />
        <button className="primary" disabled={!topic.trim()}>
          펼치기
        </button>
      </form>

      <h3>AI와 나눈 대화로 만들기</h3>
      <div className="map-import">
        <p className="small muted">
          ChatGPT, Claude 같은 AI와 나눈 대화를 텍스트 파일(txt, md)로 넣으면 가지로 나눠 드려요. 외부 AI로 보내지 않고, 원본 파일은 저장하지 않아요.
        </p>
        <input
          ref={fileRef}
          type="file"
          accept=".txt,.md,.markdown,text/plain,text/markdown"
          hidden
          onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            if (!/\.(txt|md|markdown)$/i.test(f.name) && !f.type.startsWith("text/")) return setError("txt나 md 파일만 읽을 수 있어요.");
            if (f.size > MAX_CHARS * 4) return setError("파일이 너무 커요. 10만 자까지 넣을 수 있어요. 나눠서 넣어 주세요.");
            fromText(await readText(f), f.name);
          }}
        />
        <div className="row">
          <button className="ghost" onClick={() => fileRef.current?.click()}>
            파일 고르기
          </button>
          <button className="link small" onClick={() => setPasting((p) => !p)}>
            {pasting ? "붙여넣기 닫기" : "대화 붙여넣기"}
          </button>
        </div>
        {pasting && (
          <>
            <textarea rows={6} autoFocus value={pasted} aria-label="대화 내용" placeholder="대화를 복사해 여기에 붙여 넣으세요" onChange={(e) => setPasted(e.target.value)} />
            <button className="primary wide" disabled={!pasted.trim()} onClick={() => fromText(pasted)}>
              마인드맵으로 만들기
            </button>
          </>
        )}
        {IS_DEMO && <p className="small muted">체험판에서는 대화로 만들기를 쓸 수 없어요. 직접 펼치기만 돼요.</p>}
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
