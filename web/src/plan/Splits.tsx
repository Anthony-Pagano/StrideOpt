import { formatClock } from "../lib/format";

const ORDER: [string, string][] = [
  ["swim", "Swim"],
  ["t1", "T1"],
  ["bike", "Bike"],
  ["t2", "T2"],
  ["run", "Run"],
];

export function Splits({ splits }: { splits: Record<string, number> }) {
  const known = ORDER.flatMap(([key, label]) => {
    const value = splits[key];
    return value === undefined ? [] : [{ key, label, value }];
  });
  const knownKeys = new Set(ORDER.map(([key]) => key));
  const others = Object.entries(splits)
    .filter(([key]) => !knownKeys.has(key))
    .map(([key, value]) => ({ key, label: key, value }));
  const rows = [...known, ...others];

  return (
    <dl className="flex flex-wrap gap-x-6 gap-y-2">
      {rows.map((r) => (
        <div key={r.key}>
          <dt className="text-xs text-gray-700">{r.label}</dt>
          <dd className="font-mono text-sm">{formatClock(r.value)}</dd>
        </div>
      ))}
    </dl>
  );
}
