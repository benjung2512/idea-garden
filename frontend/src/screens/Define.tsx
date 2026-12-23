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
import { useSaved } from "../resume";

/**
 * Define 묶기: 비슷한 문제 인식 카드끼리 먼저 잇고(여러 장 고르기), 그다음 그 묶음을 부를 이름과 한 문장을 적는다.
 * 이미 만든 묶음에는 카드를 끌어 놓거나 골라서 더 넣을 수 있다. AI는 요청할 때만 힌트를 준다.
 */
export default function Define({ idea, onGoGrow, memoRev }: { idea: Idea; onGoGrow: () => void; memoRev: number }) {
  const [cards, setCards] = useState<Card[]>([]);
  const [clusters, setClusters] = useState<Cluster[]>([]);
  const [selected, setSelected] = useState<number[]>([]); // 탭으로 고른 카드들 (잇기 / 드래그 대안)
  // 파고들던 묶음·이름 짓기 전의 묶음은 남겨 두어, 다시 열면 그 자리로
  const [detailId, setDetailId] = useSaved<number | null>(`idea-${idea.id}-define-cluster`, null);
  const [loaded, setLoaded] = useState(false);
  // 여러 묶음을 먼저 다 잇고 → 다 묶으면 차례로 이름 짓기. 묶음 한 문장은 "이 묶음 파고들기"의 첫 질문에서.
  const [pending, setPending] = useSaved<number[][]>(`idea-${idea.id}-define-pending`, []); // 이름 짓기 전의 이은 묶음들
  const [naming, setNaming] = useSaved<number | null>(`idea-${idea.id}-define-naming`, null); // 이름 짓는 중인 pending 번호

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 200, tolerance: 6 } }),
  );

  useEffect(() => {
    Promise.all([api.cards(idea.id).then(setCards), api.clusters(idea.id).then(setClusters)]).then(() => setLoaded(true));
  }, [idea.id]);

  // 위쪽에서 생각 메모를 적거나 고치면 여기 카드에도 바로 보이게
  useEffect(() => {
    if (!memoRev) return;
    api.cards(idea.id).then((cs) => {
      const has = new Set(cs.map((c) => c.id));
      setCards(cs);
      setSelected((xs) => xs.filter((x) => has.has(x)));
      setPending((ps) => ps.map((g) => g.filter((x) => has.has(x))).filter((g) => g.length));
    });
    api.clusters(idea.id).then(setClusters);
  }, [memoRev]); // eslint-disable-line react-hooks/exhaustive-deps

  const cardById = new Map(cards.map((c) => [c.id, c]));
  const clustered = new Set(clusters.flatMap((c) => c.card_ids));
  const linked = new Set(pending.flat());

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

  async function nameGroup(i: number, name: string) {
    let c = await api.createCluster(idea.id, name);
    for (const id of pending[i]) c = await api.addMember(c.id, id);
    setClusters((cs) => [...cs, c]);
    if (i + 1 < pending.length) setNaming(i + 1);
    else {
      setPending([]);
      setNaming(null);
    }
  }

  if (naming !== null && pending[naming]) {
    const group = pending[naming].map((id) => cardById.get(id)).filter((c): c is Card => !!c);
    return (
      <Focus
        kicker={`정의 · 이름 짓기 ${naming + 1}/${pending.length}`}
        title="이 카드들을 한마디로 부른다면?"
        sub="카드들에 공통으로 흐르는 것을 짧은 이름으로요."
        links={
          <button
            className="link small"
            onClick={() => {
              setPending((ps) => ps.slice(naming)); // 이미 이름 지은 묶음은 만들어졌고, 남은 것만 다시 고친다
              setNaming(null);
            }}
          >
            묶기로 돌아가기
          </button>
        }
      >
        <ul className="plain-list">
          {group.map((c) => (
            <li key={c.id}>{c.text}</li>
          ))}
        </ul>
        <Answer
          key={naming}
          placeholder="예: 묻기 부담, 기다리는 불안"
          button={naming + 1 < pending.length ? "다음 묶음" : "이름 짓기 끝"}
          onSubmit={(t) => nameGroup(naming, t.slice(0, 80))}
        />
      </Focus>
    );
  }

  if (!loaded && (detailId !== null || naming !== null)) return <p className="muted">불러오는 중…</p>;

  const detailFor = clusters.find((c) => c.id === detailId);
  if (detailFor) {
    const cl = detailFor;
    return (
      <ClusterDetail
        cluster={cl}
        cards={cl.card_ids.map((id) => cardById.get(id)).filter((c): c is Card => !!c)}
        onBack={() => {
          setDetailId(null);
          api.clusters(idea.id).then(setClusters); // 파고들며 적은 한 문장 반영
        }}
        onGoGrow={onGoGrow}
      />
    );
  }

  return (
    <DndContext sensors={sensors} onDragEnd={onDragEnd}>
      <section>
        <p className="muted small">
          발견 단계에서 넓게 적은 문제 인식을 이제 좁힐 차례예요. 비슷하다고 느끼는 카드끼리 눌러서 잇고, 다른 묶음도 계속 이어 보세요. 다 묶은 뒤에 이름을 붙여요.
        </p>

        <h3>발견한 문제 인식</h3>
        <div className="pool">
          {cards.length === 0 && <p className="empty">발견 단계에서 먼저 문제 인식을 적어 주세요.</p>}
          {cards.map((c) => (
            <DraggableCard
              key={c.id}
              card={c}
              inCluster={clustered.has(c.id) || linked.has(c.id)}
              selected={selected.includes(c.id)}
              onSelect={() => !linked.has(c.id) && toggle(c.id)}
            />
          ))}
        </div>
        {selected.length > 0 && (
          <div className="link-bar">
            <span className="small">{selected.length}장 골랐어요</span>
            <button className="ghost" onClick={() => setSelected([])}>
              취소
            </button>
            <button
              className="primary"
              onClick={() => {
                setPending((ps) => [...ps, selected]);
                setSelected([]);
              }}
            >
              {selected.length === 1 ? "이 카드로 묶음 시작" : `${selected.length}장 잇기`}
            </button>
          </div>
        )}

        {pending.length > 0 && (
          <>
            <h3>이은 묶음 {pending.length}개 · 이름 짓기 전</h3>
            {pending.map((g, i) => (
              <div key={i} className="cluster">
                <div className="members">
                  {g.map((id) => (
                    <span key={id} className="chip in">
                      {cardById.get(id)?.text}
                      <button
                        className="x"
                        aria-label="빼기"
                        onClick={() => setPending((ps) => ps.map((x, j) => (j === i ? x.filter((y) => y !== id) : x)).filter((x) => x.length))}
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>
                {selected.length > 0 && (
                  <button
                    className="ghost"
                    onClick={() => {
                      setPending((ps) => ps.map((x, j) => (j === i ? [...x, ...selected] : x)));
                      setSelected([]);
                    }}
                  >
                    고른 카드 여기에 더 잇기
                  </button>
                )}
              </div>
            ))}
            <button className="primary wide" onClick={() => setNaming(0)}>
              다 묶었어요 → 이름 짓기
            </button>
          </>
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
            onOpen={() => setDetailId(cl.id)}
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
      {card.source === "memo" && <span className="memo-tag">메모</span>}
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
  const [hints, setHints] = useState<Hint[] | null>(null);
  const [error, setError] = useState("");

  async function loadHints() {
    setError("");
    try {
      setHints(await api.hints(cluster.id));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "힌트를 가져오지 못했어요");
    }
  }

  const ready = cards.length > 0;

  return (
    <div ref={setNodeRef} className={`cluster ${isOver ? "over" : ""}`}>
      <div className="cluster-head">
        <strong>{cluster.name}</strong>
        <button className="link small" onClick={onDelete}>
          삭제
        </button>
      </div>
      {cluster.statement && <p className="muted small">{cluster.statement}</p>}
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
        <button className="primary" disabled={!ready} onClick={onOpen} title={ready ? "" : "카드를 한 장 이상 넣어 주세요"}>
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
