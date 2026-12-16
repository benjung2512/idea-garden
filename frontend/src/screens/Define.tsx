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
import ClusterDetail from "./ClusterDetail";
import { Answer, Focus } from "../components/Focus";
import type { Card, Cluster, Hint, Idea } from "../types";

/**
 * Define 묶기: 비슷한 문제 인식 카드끼리 먼저 잇고(여러 장 고르기), 그다음 그 묶음을 부를 이름과 한 문장을 적는다.
 * 이미 만든 묶음에는 카드를 끌어 놓거나 골라서 더 넣을 수 있다. AI는 요청할 때만 힌트를 준다.
 */
export default function Define({ idea, onGoGrow }: { idea: Idea; onGoGrow: () => void }) {
  const [cards, setCards] = useState<Card[]>([]);
  const [clusters, setClusters] = useState<Cluster[]>([]);
  const [selected, setSelected] = useState<number[]>([]); // 탭으로 고른 카드들 (잇기 / 드래그 대안)
  const [detailFor, setDetailFor] = useState<Cluster | null>(null);
  // 잇기 → 이름 → 한 문장 (한 화면에 하나씩)
  const [naming, setNaming] = useState<{ step: "name" | "statement"; ids: number[]; name: string } | null>(null);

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
    setSelected((xs) => xs.filter((x) => x !== cardId));
  }
  async function addSelectedTo(clusterId: number) {
    let c: Cluster | null = null;
    for (const id of selected) c = await api.addMember(clusterId, id);
    if (c) replace(c);
    setSelected([]);
  }
  const toggle = (id: number) => setSelected((xs) => (xs.includes(id) ? xs.filter((x) => x !== id) : [...xs, id]));

  function onDragEnd(e: DragEndEvent) {
    const cardId = Number(e.active.id);
    const over = e.over?.id;
    if (typeof over === "string" && over.startsWith("cluster-")) {
      addTo(Number(over.slice(8)), cardId);
    }
  }

  async function createLinked(ids: number[], name: string, statement: string) {
    let c = await api.createCluster(idea.id, name, statement);
    for (const id of ids) c = await api.addMember(c.id, id);
    setClusters((cs) => [...cs, c]);
    setSelected([]);
    setNaming(null);
  }

  if (naming) {
    const linked = naming.ids.map((id) => cardById.get(id)).filter((c): c is Card => !!c);
    const list = (
      <ul className="plain-list">
        {linked.map((c) => (
          <li key={c.id}>{c.text}</li>
        ))}
      </ul>
    );
    if (naming.step === "name")
      return (
        <Focus
          kicker={`정의 · 묶기 · 이은 카드 ${linked.length}장`}
          title="이 카드들을 한마디로 부른다면?"
          sub="카드들에 공통으로 흐르는 것을 짧은 이름으로요."
          links={
            <button className="link small" onClick={() => setNaming(null)}>
              카드 다시 고르기
            </button>
          }
        >
          {list}
          <Answer key="name" placeholder="예: 묻기 부담, 기다리는 불안" button="다음" onSubmit={(t) => setNaming({ ...naming, step: "statement", name: t.slice(0, 80) })} />
        </Focus>
      );
    return (
      <Focus
        kicker={`정의 · 묶기 · ${naming.name}`}
        title="이 묶음을 한 문장으로 적어 볼래요?"
        sub="누가, 어떤 상황에서, 무엇이 불편한지. 5 Whys를 시작할 때 필요해요."
        links={
          <>
            <button className="link small" onClick={() => createLinked(naming.ids, naming.name, "")}>
              나중에 적을게요
            </button>
            <button className="link small" onClick={() => setNaming({ ...naming, step: "name" })}>
              이전
            </button>
          </>
        }
      >
        {list}
        <Answer key="statement" placeholder="예: 와인을 고를 때 물어보기가 부담스럽다" button="묶음 만들기" onSubmit={(t) => createLinked(naming.ids, naming.name, t)} />
      </Focus>
    );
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
          발견 단계에서 넓게 적은 문제 인식을 이제 좁힐 차례예요. 먼저 비슷하다고 느끼는 카드끼리 눌러서 이어 보세요. 이름은 이은 다음에 붙여요.
        </p>

        <h3>발견한 문제 인식</h3>
        <div className="pool">
          {cards.length === 0 && <p className="empty">발견 단계에서 먼저 문제 인식을 적어 주세요.</p>}
          {cards.map((c) => (
            <DraggableCard
              key={c.id}
              card={c}
              inCluster={clustered.has(c.id)}
              selected={selected.includes(c.id)}
              onSelect={() => toggle(c.id)}
            />
          ))}
        </div>
        {selected.length > 0 && (
          <div className="link-bar">
            <span className="small">{selected.length}장 골랐어요</span>
            <button className="ghost" onClick={() => setSelected([])}>
              취소
            </button>
            <button className="primary" onClick={() => setNaming({ step: "name", ids: selected, name: "" })}>
              {selected.length === 1 ? "이 카드로 묶음 시작" : `${selected.length}장 잇기`}
            </button>
          </div>
        )}

        {clusters.length > 0 && <h3>묶음</h3>}
        {clusters.map((cl) => (
          <ClusterBox
            key={cl.id}
            cluster={cl}
            cards={cl.card_ids.map((id) => cardById.get(id)).filter((c): c is Card => !!c)}
            selected={selected}
            onAddSelected={() => addSelectedTo(cl.id)}
            onAddHint={(cardId) => addTo(cl.id, cardId, "hint")}
            onChange={replace}
            onDelete={async () => {
              await api.deleteCluster(cl.id);
              setClusters((cs) => cs.filter((x) => x.id !== cl.id));
            }}
            onOpen={() => setDetailFor(cl)}
          />
        ))}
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
  selected: number[];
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
        {selected.some((id) => !cluster.card_ids.includes(id)) && (
          <button className="ghost" onClick={onAddSelected}>
            고른 카드 여기에 넣기
          </button>
        )}
        <button className="ghost" onClick={loadHints}>
          비슷한 카드 보기
        </button>
        <button className="primary" disabled={!ready} onClick={onOpen} title={ready ? "" : "카드와 한 문장이 필요해요"}>
          이 묶음 파고들기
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
