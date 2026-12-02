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
export type InScopeSport = "swim" | "bike" | "run";
export const IN_SCOPE_SPORTS: readonly InScopeSport[] = ["swim", "bike", "run"];
export type BikeData = { kind: "ftp" | "twenty_min"; watts: number } | null;
export type RunData = { kind: "5k" | "10k"; seconds: number } | null;
export type SwimData = { t400: number; t200: number } | null;
/** A key is present only for a sport in the event; null means "I don't have this". */
export interface BenchmarksData {
  bike?: BikeData;
  run?: RunData;
  swim?: SwimData;
}
export type RecentData = Partial<Record<InScopeSport, number>>;

export const STEP_TITLES: Record<StepId, string> = {
  goal: "Your goal",
  dates: "Training block",
  hours: "Weekly hours",
  athlete: "About you",
  benchmarks: "Benchmarks",
  recent: "Recent training",
  review: "Review",
};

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

export function isComplete(data: WizardData): data is Required<WizardData> {
  return STEPS.every((step) => step === "review" || data[step] !== undefined);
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
