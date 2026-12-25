import { useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../api";
import type { Idea, MapNode, Mindmap } from "../types";
import { Choice, Focus, Loading } from "../components/Focus";
import { foldDeep, foldedKey } from "../mapfold";
import { hasSaved, saveNow, useSaved } from "../resume";

const UNDO = { add: "더하기 되돌리기", edit: "고치기 되돌리기", move: "옮기기 되돌리기", delete: "지우기 되돌리기" };

const MANY = 30; // 가지가 이보다 많으면 깊은 곳은 접어서 연다

type Kids = Map<number | null, MapNode[]>;

function below(kids: Kids, id: number): MapNode[] {
  return (kids.get(id) ?? []).flatMap((n) => [n, ...below(kids, n.id)]);
}

/** 마인드맵 하나: 가지를 누르면 아래에서 더하고 고친다. 언제든 원하는 가지로 더블 다이아몬드를 시작한다. */
export default function MindmapView({ id, onBack, onStart }: { id: number; onBack: () => void; onStart: (idea: Idea) => void }) {
  const [map, setMap] = useState<Mindmap | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [first] = useState(() => !hasSaved(foldedKey(id))); // 이 기기에서 처음 여는 맵
  const [foldedIds, setFoldedIds] = useSaved<number[]>(foldedKey(id), []);
  const folded = useMemo(() => new Set(foldedIds), [foldedIds]);
  const setFolded = (next: (f: Set<number>) => Set<number>) => setFoldedIds((f) => [...next(new Set(f))]);
  const [mode, setMode] = useState<"add" | "edit" | "move">("add");
  const [text, setText] = useState("");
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
      },
      () => onBack(), // 지워진 마인드맵이면 목록으로
    );
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps

  const kids: Kids = useMemo(() => {
    const k: Kids = new Map();
    map?.nodes.forEach((n) => k.set(n.parent_id, [...(k.get(n.parent_id) ?? []), n]));
    return k;
  }, [map]);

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
  }

  async function submit() {
    const t = text.trim();
    if (!t || busy) return;
    if (mode === "edit") {
      if (await act(() => api.editNode(node.id, { text: t }))) {
        setMode("add");
        setText("");
      }
    } else if (await act(() => api.addNode(map!.id, node.id, t))) {
      setText("");
      setFolded((f) => new Set([...f].filter((x) => x !== node.id)));
      inputRef.current?.focus(); // 떠오르는 대로 계속 적는다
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

  if (starting) return <StartFromMap map={map} topic={node} branches={below(kids, node.id)} onClose={() => setStarting(false)} onStart={onStart} />;

  const branch = (n: MapNode, depth: number) => {
    const cs = kids.get(n.id) ?? [];
    const shut = folded.has(n.id);
    return (
      <li key={n.id} className={`mm-branch d${Math.min(depth, 3)}`}>
        <div className="mm-cell">
          <button className={`mm-node${n.id === node.id ? " on" : ""}${n.source === "ai" ? " ai" : ""}`} aria-pressed={n.id === node.id} onClick={() => pick(n)}>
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
    <section className="mm-screen">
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

      <div className="mm-panel">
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
            <p className="mm-picked">{node.text}</p>
            {node.note && (
              <details className="mm-note" key={node.id}>
                <summary className="small muted">{node.source === "ai" ? "AI가 한 말 보기" : "원래 글 보기"}</summary>
                <p className="small">{node.note}</p>
              </details>
            )}
            <form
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
                aria-label={mode === "edit" ? "가지 고치기" : "가지 더하기"}
                placeholder={mode === "edit" ? "가지 고치기" : "여기서 떠오르는 생각"}
                onChange={(e) => setText(e.target.value)}
              />
              <button className="ghost" disabled={busy || !text.trim()}>
                {mode === "edit" ? "고치기" : "가지 더하기"}
              </button>
            </form>
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
            <div className="mm-tools">
              {mode === "edit" ? (
                <button
                  className="link small"
                  onClick={() => {
                    setMode("add");
                    setText("");
                  }}
                >
                  고치지 않기
                </button>
              ) : (
                <button
                  className="link small"
                  onClick={() => {
                    setMode("edit");
                    setText(node.text);
                    inputRef.current?.focus();
                  }}
                >
                  고치기
                </button>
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
              <button className="primary mm-start" onClick={() => setStarting(true)}>
                이 생각 키우기
              </button>
            </div>
          </>
        )}
      </div>
    </section>
  );
}

/** 더블 다이아몬드로 넘어가기: 가져갈 가지를 고르고, 첫 번째 다이아부터 할지 바로 두 번째로 갈지 사용자가 고른다. */
function StartFromMap({
  map,
  topic,
  branches,
  onClose,
  onStart,
}: {
  map: Mindmap;
  topic: MapNode;
  branches: MapNode[];
  onClose: () => void;
  onStart: (idea: Idea) => void;
}) {
  // 내가 쓴 생각은 미리 골라 두고, AI가 한 말은 직접 고른 것만 가져간다
  const [keep, setKeep] = useState<Set<number>>(() => new Set(branches.filter((b) => b.source !== "ai").slice(0, 100).map((b) => b.id)));
  const [step, setStep] = useState<"pick" | "where" | "problem">(branches.length ? "pick" : "where");
  const [hmw, setHmw] = useState("");
  const [who, setWho] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function go(to: "discover" | "develop") {
    setBusy(true);
    setError("");
    try {
      const r = await api.startFromMap(map.id, { node_id: topic.id, keep_ids: [...keep], to, ...(to === "develop" ? { hmw_text: hmw.trim(), who: who.trim() || undefined } : {}) });
      // 키우기 화면이 고른 다이아에서 열리도록
      saveNow(`idea-${r.idea.id}-stage`, to === "develop" ? "grow" : "discover");
      if (r.definition_id) saveNow(`idea-${r.idea.id}-def`, r.definition_id);
      onStart(r.idea);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "시작하지 못했어요. 잠시 뒤 다시 해 주세요.");
      setBusy(false);
    }
  }

  const back = (to: () => void, label: string) => (
    <button className="link small" onClick={to}>
      {label}
    </button>
  );
  const err = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );

  if (step === "pick")
    return (
      <Focus
        kicker={topic.text}
        title="어떤 생각을 가져갈까요?"
        sub="고른 가지는 카드가 되어 따라가요. 나머지는 마인드맵에 그대로 있어요."
        links={
          <>
            {back(() => setKeep(new Set(branches.slice(0, 100).map((b) => b.id))), "모두 고르기")}
            {back(() => setKeep(new Set()), "모두 빼기")}
            {back(onClose, "마인드맵으로")}
          </>
        }
      >
        <div className="mm-picks">
          {branches.map((b) => (
            <label key={b.id} className="check">
              <input
                type="checkbox"
                checked={keep.has(b.id)}
                onChange={() =>
                  setKeep((k) => {
                    const n = new Set(k);
                    if (!n.delete(b.id)) n.add(b.id);
                    return n;
                  })
                }
              />
              <span>
                {b.text} {b.source === "ai" && <span className="badge">AI가 한 말</span>}
              </span>
            </label>
          ))}
        </div>
        <button className="primary wide" disabled={keep.size > 100} onClick={() => setStep("where")}>
          {keep.size > 100 ? "100개까지 가져갈 수 있어요" : keep.size ? `${keep.size}개 가져가기` : "주제만 가져가기"}
        </button>
      </Focus>
    );

  if (step === "where")
    return (
      <Focus kicker={topic.text} title="어디서부터 이어 갈까요?" links={back(branches.length ? () => setStep("pick") : onClose, "뒤로")}>
        <Choice hint="문제를 더 넓게 보고, 묶어서 정의해요" onClick={() => !busy && go("discover")}>
          문제를 더 살펴보기
        </Choice>
        <Choice hint="발견과 정의를 건너뛰고 두 번째 다이아로 가요" onClick={() => setStep("problem")}>
          바로 해결책 떠올리기
        </Choice>
        {err}
      </Focus>
    );

  return (
    <Focus
      kicker={topic.text}
      title="어떤 문제를 풀고 싶나요?"
      sub="해결책을 떠올릴 때 계속 보일 한 문장이에요. 발견과 정의는 나중에 언제든 돌아가서 할 수 있어요."
      links={back(() => setStep("where"), "뒤로")}
    >
      <button type="button" className="example" onClick={() => setHmw(`어떻게 하면 "${topic.text}" 문제를 덜 수 있을까?`)}>
        <span className="muted small">예시</span> 어떻게 하면 "{topic.text}" 문제를 덜 수 있을까?
      </button>
      <textarea rows={3} autoFocus value={hmw} maxLength={500} aria-label="풀고 싶은 문제" placeholder="어떻게 하면 …할 수 있을까?" onChange={(e) => setHmw(e.target.value)} />
      <input value={who} maxLength={200} aria-label="누구의 문제인지" placeholder="누구의 문제인가요? (비워도 돼요)" onChange={(e) => setWho(e.target.value)} />
      {err}
      <button className="primary wide" disabled={busy || !hmw.trim()} onClick={() => go("develop")}>
        해결책 떠올리러 가기
      </button>
    </Focus>
  );
}
