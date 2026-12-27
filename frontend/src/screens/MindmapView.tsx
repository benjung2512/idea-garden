import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../api";
import type { Idea, MapNode, Mindmap } from "../types";
import { Loading } from "../components/Focus";
import NodeCard from "../components/NodeCard";
import { below, foldDeep, foldedKey, kidsOf } from "../mapfold";
import { hasSaved, saveNow, useSaved } from "../resume";
import StartFromMap from "./StartFromMap";

const UNDO = { add: "더하기 되돌리기", edit: "고치기 되돌리기", move: "옮기기 되돌리기", delete: "지우기 되돌리기", detail: "세부 내용 되돌리기" };

const MANY = 30; // 가지가 이보다 많으면 깊은 곳은 접어서 연다

/** 마인드맵 하나: 가지를 누르면 아래에서 더하고 고친다. 언제든 원하는 가지로 더블 다이아몬드를 시작한다. */
export default function MindmapView({
  id,
  onBack,
  onStart,
  onRecord,
}: {
  id: number;
  onBack: () => void;
  onStart: (idea: Idea) => void;
  onRecord: () => void; // 기록하기 화면으로
}) {
  const [map, setMap] = useState<Mindmap | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [first] = useState(() => !hasSaved(foldedKey(id))); // 이 기기에서 처음 여는 맵
  const [foldedIds, setFoldedIds] = useSaved<number[]>(foldedKey(id), []);
  const folded = useMemo(() => new Set(foldedIds), [foldedIds]);
  const setFolded = (next: (f: Set<number>) => Set<number>) => setFoldedIds((f) => [...next(new Set(f))]);
  const [mode, setMode] = useState<"add" | "edit" | "move" | "point">("add");
  const [text, setText] = useState("");
  const [writing, setWriting] = useState(false); // 세부 내용이 있는 가지는 누르기 전까지 적는 칸을 접어 둔다
  const [wide, setWide] = useState(false);
  const [sorting, setSorting] = useState(false);
  const [starting, setStarting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api.mindmap(id).then(
      (m) => {
        setMap(m);
        if (first && m.nodes.length > MANY) setFoldedIds(foldDeep(m.nodes));
        setPicked(m.nodes.find((n) => n.parent_id === null)!.id);
        if (!m.details_todo) return;
        setSorting(true);
        api
          .fillDetails(id)
          .then((r) => {
            // 기다리는 동안 고친 것을 덮지 않게 세부 내용만 옮긴다
            const got = new Map(r.nodes.map((n) => [n.id, n.detail]));
            setMap((now) => now && { ...now, nodes: now.nodes.map((n) => ({ ...n, detail: got.get(n.id) ?? n.detail })) });
          })
          .catch(() => {}) // 원문에서 고른 것을 그대로 보여 준다
          .finally(() => setSorting(false));
      },
      () => onBack(), // 지워진 마인드맵이면 목록으로
    );
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const kids = useMemo(() => kidsOf(map?.nodes ?? []), [map]);

  if (!map) return <Loading text="마인드맵을 여는 중…" />;
  const root = kids.get(null)![0];
  const node = map.nodes.find((n) => n.id === picked) ?? root;

  async function act(f: () => Promise<Mindmap>) {
    setBusy(true);
    setError("");
    try {
      setMap(await f());
      return true;
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "저장하지 못했어요. 잠시 뒤 다시 해 주세요.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  function pick(n: MapNode) {
    if (mode === "move" && n.id !== node.id) {
      act(() => api.editNode(node.id, { parent_id: n.id })).then((ok) => ok && setMode("add"));
      return;
    }
    setPicked(n.id);
    setMode("add");
    setText("");
    setError("");
    setWriting(false);
  }

  async function submit() {
    const t = text.trim();
    if (!t || busy) return;
    if (mode === "point") {
      if (await act(() => api.editNode(node.id, { add_point: t }))) {
        setText("");
        inputRef.current?.focus();
      }
      return;
    }
    if (mode === "edit") {
      if (await act(() => api.editNode(node.id, { text: t }))) {
        setMode("add");
        setText("");
        setWriting(false);
      }
    } else if (await act(() => api.addNode(map!.id, node.id, t))) {
      setText("");
      setFolded((f) => new Set([...f].filter((x) => x !== node.id)));
      inputRef.current?.focus(); // 떠오르는 대로 계속 적는다
    }
  }

  /** 기록하기 화면에 다른 기록과 나란히 남기고 그리로 간다 */
  async function record() {
    setBusy(true);
    setError("");
    try {
      if (!root.idea_id) await api.recordMindmap(map!.id);
      onRecord();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "기록에 남기지 못했어요. 잠시 뒤 다시 해 주세요.");
      setBusy(false);
    }
  }

  async function undo() {
    setBusy(true);
    setError("");
    try {
      const next = await api.undoMindmap(map!.id);
      const was = new Map(map!.nodes.map((n) => [n.id, n]));
      // 되돌아온 가지를 골라 어디가 바뀌었는지 보이게 한다. 지운 가지는 위 가지가 먼저 온다
      const back = next.nodes.filter((n) => !was.has(n.id));
      const changed =
        back.find((n) => was.has(n.parent_id!)) ?? next.nodes.find((n) => n.text !== was.get(n.id)?.text || n.parent_id !== was.get(n.id)?.parent_id);
      const kept = next.nodes.some((n) => n.id === node.id) ? node.id : node.parent_id;
      const to = changed?.id ?? kept;
      setMap(next);
      setPicked(to);
      const up = new Set<number>(); // 접힌 가지 안이면 펼친다
      for (let n = next.nodes.find((x) => x.id === to); n?.parent_id; n = next.nodes.find((x) => x.id === n!.parent_id)) up.add(n.parent_id);
      setFolded((f) => new Set([...f].filter((x) => !up.has(x))));
      setMode("add");
      if (mode === "edit") setText("");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "되돌리지 못했어요. 잠시 뒤 다시 해 주세요.");
    } finally {
      setBusy(false);
    }
  }

  if (starting) return <StartFromMap map={map} topic={node} closeLabel="마인드맵으로" onClose={() => setStarting(false)} onStart={onStart} />;

  /** 아래 칸을 열고 바로 적게 한다 */
  function write(next: "add" | "edit" | "point") {
    setMode(next);
    setText(next === "edit" ? node.text : "");
    setWriting(true);
    setTimeout(() => inputRef.current?.focus());
  }
  const card = !!node.detail || !!node.note;
  const label = { add: "가지 더하기", edit: "가지 고치기", point: "내용 추가", move: "" }[mode];

  const branch = (n: MapNode, depth: number) => {
    const cs = kids.get(n.id) ?? [];
    const shut = folded.has(n.id);
    return (
      <li key={n.id} className={`mm-branch d${Math.min(depth, 3)}`}>
        <div className="mm-cell">
          <button className={`mm-node${n.id === node.id ? " on" : ""}${n.source === "ai" ? " ai" : ""}`} aria-pressed={n.id === node.id} onClick={(e) => {
              pick(n);
              const at = e.currentTarget;
              setTimeout(() => at.scrollIntoView({ block: "nearest", behavior: "smooth" })); // 아래 칸에 가리지 않게
            }}
          >
            {n.text}
            {n.idea_id && n.card_id && <span className="mm-tag">키우는 중</span>}
          </button>
          {cs.length > 0 && depth > 0 && (
            <button
              className="mm-fold"
              aria-label={shut ? `${n.text} 펼치기` : `${n.text} 접기`}
              onClick={() => setFolded((f) => (shut ? new Set([...f].filter((x) => x !== n.id)) : new Set([...f, n.id])))}
            >
              {shut ? `+${cs.length}` : "−"}
            </button>
          )}
        </div>
        {cs.length > 0 && !shut && <ul className="mm-kids">{cs.map((c) => branch(c, depth + 1))}</ul>}
      </li>
    );
  };

  return (
    <section className={`mm-screen${card ? " with-card" : ""}`}>
      <div className="mm-bar">
        <button className="link" onClick={onBack}>
          ← 마인드맵 목록
        </button>
        {map.undo && (
          <button className="link small" disabled={busy} onClick={undo}>
            {UNDO[map.undo]}
          </button>
        )}
        {node.id === root.id && (
          <button
            className="link small"
            onClick={async () => {
              if (!window.confirm("이 마인드맵을 지울까요? 여기서 시작한 주제는 남아요.")) return;
              await api.deleteMindmap(map.id);
              saveNow(foldedKey(map.id), undefined);
              onBack();
            }}
          >
            마인드맵 지우기
          </button>
        )}
      </div>

      <div className="mm-scroll">
        <ul className="mm-tree">{branch(root, 0)}</ul>
      </div>

      <div className={`mm-panel${wide && card ? " wide" : ""}`}>
        {mode === "move" ? (
          <>
            <p className="small">
              <b>{node.text}</b> 가지를 어디 아래로 옮길까요? 옮길 자리의 가지를 눌러 주세요.
            </p>
            <button className="link small" onClick={() => setMode("add")}>
              옮기지 않기
            </button>
          </>
        ) : (
          <>
            {card ? (
              <NodeCard
                key={node.id}
                node={node}
                from={node.source === "ai" ? "AI가 한 말" : map.nodes.some((n) => n.source === "ai" || n.source === "me") ? "원본 대화" : "원본 글"}
                sorting={sorting}
                wide={wide}
                busy={busy}
                onWide={() => setWide(!wide)}
                onAdd={() => write("point")}
                onDrop={(p) => act(() => api.editNode(node.id, { drop_point: p }))}
              />
            ) : (
              <p className="mm-picked">{node.text}</p>
            )}
            {(writing || !card) && <form
              className="composer"
              onSubmit={(e) => {
                e.preventDefault();
                submit();
              }}
            >
              <input
                ref={inputRef}
                value={text}
                maxLength={200}
                aria-label={label}
                placeholder={mode === "edit" ? "가지 고치기" : mode === "point" ? "이 가지에 더할 내용" : "여기서 떠오르는 생각"}
                onChange={(e) => setText(e.target.value)}
              />
              <button className="ghost" disabled={busy || !text.trim()}>
                {mode === "edit" ? "고치기" : mode === "point" ? "추가" : "가지 더하기"}
              </button>
            </form>}
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <div className="mm-tools">
              {mode === "edit" || mode === "point" ? (
                <button
                  className="link small"
                  onClick={() => {
                    setMode("add");
                    setText("");
                    setWriting(false);
                  }}
                >
                  {mode === "edit" ? "고치지 않기" : "그만 적기"}
                </button>
              ) : (
                <>
                  {card ? (
                    !writing && (
                      <button className="link small" onClick={() => write("add")}>
                        가지 더하기
                      </button>
                    )
                  ) : (
                    <button className="link small" onClick={() => write("point")}>
                      내용 추가
                    </button>
                  )}
                  <button className="link small" onClick={() => write("edit")}>
                    고치기
                  </button>
                </>
              )}
              {node.id !== root.id && (
                <>
                  <button className="link small" onClick={() => setMode("move")}>
                    옮기기
                  </button>
                  <button
                    className="link small"
                    disabled={busy}
                    onClick={async () => {
                      const n = below(kids, node.id).length;
                      if (n > 0 && !window.confirm(`아래 가지 ${n}개도 함께 지워져요. 지울까요?`)) return;
                      const up = node.parent_id;
                      if (await act(() => api.deleteNode(node.id))) setPicked(up);
                    }}
                  >
                    지우기
                  </button>
                </>
              )}
              {node.id === root.id && (
                <button className="link small" disabled={busy} onClick={record}>
                  {root.idea_id ? "기록에서 보기" : "기록에 남기기"}
                </button>
              )}
              <button className="primary mm-start" onClick={() => setStarting(true)}>
                {node.id === root.id ? "이 마인드맵 키우기" : "이 생각 키우기"}
              </button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}
