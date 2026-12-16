/** 한 문장 카드. 형식은 잠정이라 style(theme, emoji)만 받는다. */
export default function OneLine({
  sentence,
  style,
}: {
  sentence: string;
  style: { theme?: string; emoji?: string } | null;
}) {
  const theme = style?.theme ?? "forest";
  return (
    <div className={`oneline t-${theme}`}>
      <span className="oneline-emoji">{style?.emoji ?? "🌱"}</span>
      <p>{sentence}</p>
    </div>
  );
}
