import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

export const STEPS = [
  "goal",
  "dates",
  "hours",
  "athlete",
  "benchmarks",
  "recent",
  "review",
] as const;
export type StepId = (typeof STEPS)[number];

export interface GoalData {
  eventId: string;
  goalSeconds: number;
}
export interface DatesData {
  start: string;
  race: string;
}
export interface HoursData {
  ceiling: number;
}
export interface AthleteData {
  gender: "male" | "female";
  ageGroup: string;
}
// Placeholder: Task 6 completes this type.
export type BenchmarksData = Record<string, unknown>;
// Placeholder: Task 6 completes this type.
export type RecentData = Record<string, number>;

export interface WizardData {
  goal?: GoalData;
  dates?: DatesData;
  hours?: HoursData;
  athlete?: AthleteData;
  benchmarks?: BenchmarksData;
  recent?: RecentData;
}

export interface WizardApi {
  data: WizardData;
  save: <K extends keyof WizardData>(
    key: K,
    value: NonNullable<WizardData[K]>,
  ) => void;
  reset: () => void;
}

/** The first step with no saved data, or "review" when all are filled. */
export function firstIncompleteStep(data: WizardData): StepId {
  for (const step of STEPS) {
    if (step !== "review" && data[step] === undefined) return step;
  }
  return "review";
}

const WizardContext = createContext<WizardApi | null>(null);

export function WizardProvider({
  initial,
  children,
}: {
  initial?: Partial<WizardData>;
  children: ReactNode;
}) {
  const [data, setData] = useState<WizardData>(() => ({ ...initial }));

  const save = useCallback(
    <K extends keyof WizardData>(key: K, value: NonNullable<WizardData[K]>) => {
      setData((prev) => {
        const next: WizardData = { ...prev, [key]: value };
        // A different event invalidates everything that depends on it.
        if (
          key === "goal" &&
          prev.goal &&
          prev.goal.eventId !== (value as GoalData).eventId
        ) {
          delete next.athlete;
          delete next.benchmarks;
          delete next.recent;
        }
        return next;
      });
    },
    [],
  );
  const reset = useCallback(() => {
    setData({});
  }, []);

  const api = useMemo(() => ({ data, save, reset }), [data, save, reset]);
  return (
    <WizardContext.Provider value={api}>{children}</WizardContext.Provider>
  );
}

export function useWizard(): WizardApi {
  const ctx = useContext(WizardContext);
  if (!ctx) throw new Error("useWizard must be used inside WizardProvider");
  return ctx;
}
