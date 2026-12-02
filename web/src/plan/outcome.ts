import type { PlanResult } from "../api/types";
import { formatClock, formatHeaderTime } from "../lib/format";

export function headline(result: PlanResult): { text: string; qualified: boolean } {
  const goal = formatHeaderTime(result.goal_seconds);
  if (result.qualified) {
    return {
      text: `On track: predicted ${formatHeaderTime(result.predicted_finish_seconds)} vs goal ${goal}`,
      qualified: true,
    };
  }
  const miss = result.miss_seconds ?? result.predicted_finish_seconds - result.goal_seconds;
  const sub = miss > 0 && miss < 60;
  const closest = sub
    ? formatClock(result.predicted_finish_seconds)
    : formatHeaderTime(result.predicted_finish_seconds);
  const over = sub
    ? `${String(Math.round(miss))} s over`
    : `${String(Math.round(miss / 60))} min over`;
  return { text: `No plan reaches ${goal}. Closest: ${closest} (${over}).`, qualified: false };
}
