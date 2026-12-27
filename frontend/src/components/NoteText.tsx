/** 가지의 세부 내용. 접어 넣은 아래 가지("- 이름")는 굵게, 거기 딸린 글은 그 아래에 들여 보여 준다. */
export default function NoteText({ note }: { note: string }) {
  return (
    <div className="note-text small">
      {note
        .split("\n")
        .filter((x) => x.trim())
        .map((line, i) => {
          const pad = line.length - line.trimStart().length;
          const name = line.trimStart().startsWith("- ");
          return (
            <p key={i} className={name ? "note-name" : undefined} style={{ paddingLeft: Math.min(pad, 6) * 6 }}>
              {name ? line.trimStart().slice(2) : line.trim()}
            </p>
          );
        })}
    </div>
  );
}
