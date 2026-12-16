/** 1~5 점수 버튼 */
export default function Scale({
  value,
  onChange,
  disabled,
}: {
  value: number | null;
  onChange: (v: number) => void;
  disabled?: boolean;
}) {
  return (
    <div className="scale">
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} className={value === n ? "on" : ""} disabled={disabled} onClick={() => onChange(n)}>
          {n}
        </button>
      ))}
    </div>
  );
}
