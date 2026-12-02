export type PlanViewMode = "grid" | "list";

const OPTIONS: { mode: PlanViewMode; label: string }[] = [
  { mode: "grid", label: "Calendar" },
  { mode: "list", label: "List" },
];

export function ViewToggle({
  mode,
  onChange,
}: {
  mode: PlanViewMode;
  onChange: (mode: PlanViewMode) => void;
}) {
  return (
    <div className="inline-flex overflow-hidden rounded border border-gray-400">
      {OPTIONS.map((o) => (
        <button
          key={o.mode}
          type="button"
          aria-pressed={mode === o.mode}
          onClick={() => {
            onChange(o.mode);
          }}
          className={`px-3 py-1.5 text-sm font-medium ${
            mode === o.mode ? "bg-gray-900 text-white" : "bg-white text-gray-900"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
