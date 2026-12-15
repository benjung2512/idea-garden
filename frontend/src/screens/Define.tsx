import { useEffect, useState } from "react";
import {
  DndContext,
  PointerSensor,
  TouchSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { api, ApiError } from "../api";
import AskList from "../components/AskList";
import ClusterDetail from "./ClusterDetail";
import type { Card, Cluster, Hint, Idea, Question } from "../types";

/** Define: 사용자가 직접 카드를 끌어 묶음에 넣는다. AI는 요청할 때만 힌트를 준다. */
export default function Define({ idea, onGoGrow }: { idea: Idea; onGoGrow: () => void }) {
  const [cards, setCards] = useState<Card[]>([]);
  const [clusters, setClusters] = useState<Cluster[]>([]);
  const [selected, setSelected] = useState<number | null>(null); // 탭으로 고른 카드 (드래그 대안)
  const [detailFor, setDetailFor] = useState<Cluster | null>(null);
  const [newName, setNewName] = useState("");

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 200, tolerance: 6 } }),
  );

  useEffect(() => {
    api.cards(idea.id).then(setCards);
    api.clusters(idea.id).then(setClusters);
  }, [idea.id]);

  const cardById = new Map(cards.map((c) => [c.id, c]));
  const clustered = new Set(clusters.flatMap((c) => c.card_ids));

  function replace(c: Cluster) {
    setClusters((cs) => cs.map((x) => (x.id === c.id ? c : x)));
  }

  async function addTo(clusterId: number, cardId: number, by: "user" | "hint" = "user") {
    replace(await api.addMember(clusterId, cardId, by));
    setSelected(null);
  }

  function onDragEnd(e: DragEndEvent) {
    const cardId = Number(e.active.id);
    const over = e.over?.id;
    if (typeof over === "string" && over.startsWith("cluster-")) {
      addTo(Number(over.slice(8)), cardId);
    }
  }

  async function create() {
    const name = newName.trim();
    if (!name) return;
    const c = await api.createCluster(idea.id, name);
    setClusters((cs) => [...cs, c]);
    setNewName("");
  }

  if (detailFor) {
    const cl = clusters.find((c) => c.id === detailFor.id) ?? detailFor;
    return (
      <ClusterDetail
        cluster={cl}
        cards={cl.card_ids.map((id) => cardById.get(id)).filter((c): c is Card => !!c)}
        onBack={() => setDetailFor(null)}
        onGoGrow={onGoGrow}
      />
    );
  }

  return (
    <DndContext sensors={sensors} onDragEnd={onDragEnd}>
      <section>
        <p className="muted small">
          발견 단계에서 넓게 적은 문제 인식을 이제 좁힐 차례예요. 비슷한 것끼리 직접 묶어 보세요. 카드를 끌어다 놓거나, 카드를 누른 뒤 묶음의 “여기에 넣기”를 눌러요.
        </p>

        <h3>발견한 문제 인식</h3>
        <div className="pool">
          {cards.length === 0 && <p className="empty">발견 단계에서 먼저 문제 인식을 적어 주세요.</p>}
          {cards.map((c) => (
            <DraggableCard
              key={c.id}
              card={c}
              inCluster={clustered.has(c.id)}
              selected={selected === c.id}
              onSelect={() => setSelected(selected === c.id ? null : c.id)}
            />
          ))}
        </div>

        <h3>묶음</h3>
        <div className="new-cluster">
          <input
            placeholder="새 묶음 이름 (예: 대중교통 대기)"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && !e.nativeEvent.isComposing && create()}
          />
          <button className="primary" disabled={!newName.trim()} onClick={create}>
            만들기
          </button>
        </div>
        {clusters.map((cl) => (
          <ClusterBox
            key={cl.id}
            cluster={cl}
            cards={cl.card_ids.map((id) => cardById.get(id)).filter((c): c is Card => !!c)}
            selected={selected}
            onAddSelected={() => selected && addTo(cl.id, selected)}
            onAddHint={(cardId) => addTo(cl.id, cardId, "hint")}
            onChange={replace}
            onDelete={async () => {
              await api.deleteCluster(cl.id);
              setClusters((cs) => cs.filter((x) => x.id !== cl.id));
            }}
            onOpen={() => setDetailFor(cl)}
          />
        ))}
        {clusters.length >= 2 && <Links ideaId={idea.id} clusters={clusters} />}
      </section>
    </DndContext>
  );
}

function DraggableCard({
  card,
  inCluster,
  selected,
  onSelect,
}: {
  card: Card;
  inCluster: boolean;
  selected: boolean;
  onSelect: () => void;
}) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: String(card.id) });
  const style = transform ? { transform: `translate(${transform.x}px, ${transform.y}px)`, zIndex: 10 } : undefined;
  return (
    <div
      ref={setNodeRef}
      style={style}
      {...listeners}
      {...attributes}
      onClick={onSelect}
      className={`chip ${selected ? "selected" : ""} ${isDragging ? "dragging" : ""} ${inCluster ? "used" : ""}`}
    >
      {card.text}
    </div>
  );
}

function ClusterBox({
  cluster,
  cards,
  selected,
  onAddSelected,
  onAddHint,
  onChange,
  onDelete,
  onOpen,
}: {
  cluster: Cluster;
  cards: Card[];
  selected: number | null;
  onAddSelected: () => void;
  onAddHint: (cardId: number) => void;
  onChange: (c: Cluster) => void;
  onDelete: () => void;
  onOpen: () => void;
}) {
  const { setNodeRef, isOver } = useDroppable({ id: `cluster-${cluster.id}` });
  const [statement, setStatement] = useState(cluster.statement ?? "");
  const [hints, setHints] = useState<Hint[] | null>(null);
  const [error, setError] = useState("");

  async function saveStatement() {
    if (statement.trim() === (cluster.statement ?? "")) return;
    onChange(await api.updateCluster(cluster.id, { statement: statement.trim() }));
  }

  async function loadHints() {
    setError("");
    try {
      setHints(await api.hints(cluster.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "힌트를 가져오지 못했어요");
    }
  }

  const ready = cards.length > 0 && !!cluster.statement?.trim();

  return (
    <div ref={setNodeRef} className={`cluster ${isOver ? "over" : ""}`}>
      <div className="cluster-head">
        <strong>{cluster.name}</strong>
        <button className="link small" onClick={onDelete}>
          삭제
        </button>
      </div>
      <textarea
        rows={2}
        placeholder="이 묶음을 한 문장으로 적어 보세요 (5Whys 전에 필요해요)"
        value={statement}
        onChange={(e) => setStatement(e.target.value)}
        onBlur={saveStatement}
      />
      <div className="members">
        {cards.length === 0 && <p className="muted small">카드를 여기로 끌어 놓으세요</p>}
        {cards.map((c) => (
          <span key={c.id} className="chip in">
            {c.text}
            <button
              className="x"
              aria-label="빼기"
              onClick={async () => onChange(await api.removeMember(cluster.id, c.id))}
            >
              ×
            </button>
          </span>
        ))}
      </div>
      <div className="cluster-actions">
        {selected && !cluster.card_ids.includes(selected) && (
          <button className="ghost" onClick={onAddSelected}>
            여기에 넣기
          </button>
        )}
        <button className="ghost" onClick={loadHints}>
          비슷한 카드 보기
        </button>
        <button className="primary" disabled={!ready} onClick={onOpen} title={ready ? "" : "카드와 한 문장이 필요해요"}>
          들여다보기 (5Whys·문제 정의)
        </button>
      </div>
      {error && <p className="error">{error}</p>}
      {hints && (
        <div className="hints">
          {hints.length === 0 && <p className="muted small">더 보여 줄 카드가 없어요.</p>}
          {hints.map((h) => (
            <div key={h.card.id} className="hint">
              <span>{h.card.text}</span>
              <button
                className="link small"
                onClick={() => {
                  onAddHint(h.card.id);
                  setHints((hs) => hs?.filter((x) => x.card.id !== h.card.id) ?? null);
                }}
              >
                넣기
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** 묶음 여러 개 사이의 연결고리 질문 */
function Links({ ideaId, clusters }: { ideaId: number; clusters: Cluster[] }) {
  const [picked, setPicked] = useState<number[]>([]);
  const [qs, setQs] = useState<Question[]>([]);
  useEffect(() => {
    api.linkList(ideaId).then(setQs);
  }, []);
  const toggle = (id: number) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  return (
    <div className="links">
      <h3>묶음 사이 연결고리</h3>
      <p className="muted small">두 개 이상 고르면, 묶음들 사이에 숨은 연결을 묻는 질문을 받아요.</p>
      <div className="pick">
        {clusters.map((c) => (
          <label key={c.id} className={`pill ${picked.includes(c.id) ? "on" : ""}`}>
            <input type="checkbox" checked={picked.includes(c.id)} onChange={() => toggle(c.id)} />
            {c.name}
          </label>
        ))}
      </div>
      <AskList
        questions={qs}
        setQuestions={setQs}
        onAsk={() => api.linkAsk(picked)}
        askLabel="연결고리 질문 받기"
        disabled={picked.length < 2}
      />
    </div>
  );
}
