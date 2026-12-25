import { useState } from "react";
import { api, ApiError } from "../api";
import type { Idea, IdeaMap } from "../types";
import MapPicker from "../components/MapPicker";
import { CARRY_MAX, below, kidsOf } from "../mapfold";

/** 이 주제로 가져온 생각들의 가지 번호 (주제 자신은 빼고) */
export const carried = (im: IdeaMap) => below(kidsOf(im.map.nodes), im.node_id).filter((n) => n.card_id).map((n) => n.id);

/** 이미 키우는 주제에서: 마인드맵에서 가져온 생각을 덜어 내거나 더 가져온다. 덜어 낸 생각은 맵에 남는다. */
export default function MapCards({ idea, from, onClose, onDone }: { idea: Idea; from: IdeaMap; onClose: () => void; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const had = carried(from);
  const change = (ids: number[]) => ({
    more: ids.filter((i) => !had.includes(i)),
    less: had.filter((i) => !ids.includes(i) && !from.locked.includes(i)),
  });

  async function save(ids: number[]) {
    const { more, less } = change(ids);
    setBusy(true);
    setError("");
    try {
      if (less.length) await api.returnToMap(idea.id, less);
      if (more.length) await api.startFromMap(from.map.id, { node_id: from.node_id, keep_ids: more, to: "discover" });
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "바꾸지 못했어요. 잠시 뒤 다시 해 주세요.");
      setBusy(false);
    }
  }

  return (
    <MapPicker
      nodes={from.map.nodes}
      topic={from.map.nodes.find((n) => n.id === from.node_id)!}
      kicker="마인드맵에서 온 생각"
      selected={had}
      locked={from.locked}
      startWith={had.length > CARRY_MAX ? "parts" : "each"}
      button={(ids) => {
        const { more, less } = change(ids);
        if (!more.length && !less.length) return "이대로 두기";
        return less.length ? `${ids.length}개만 다루기 (${less.length}개는 맵에 두기)` : `${more.length}개 더 가져오기`;
      }}
      busy={busy}
      error={
        error && (
          <p className="error" role="alert">
            {error}
          </p>
        )
      }
      links={
        <button className="link small" onClick={onClose}>
          돌아가기
        </button>
      }
      onDone={save}
    />
  );
}
