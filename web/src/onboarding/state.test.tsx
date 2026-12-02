import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import {
  firstIncompleteStep,
  useWizard,
  WizardProvider,
  type WizardData,
} from "./state";

const full: WizardData = {
  goal: { eventId: "a", goalSeconds: 100 },
  dates: { start: "2027-01-04", race: "2027-04-25" },
  hours: { ceiling: 10 },
  athlete: { gender: "male", ageGroup: "30-34" },
  benchmarks: { run: { kind: "5k", seconds: 1260 } },
  recent: { swim: 1 },
};

function setup(initial: Partial<WizardData>) {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <WizardProvider initial={initial}>{children}</WizardProvider>
  );
  return renderHook(() => useWizard(), { wrapper });
}

describe("wizard state", () => {
  it("changing the event clears athlete, benchmarks and recent", () => {
    const { result } = setup(full);
    act(() => {
      result.current.save("goal", { eventId: "b", goalSeconds: 100 });
    });
    expect(result.current.data.goal?.eventId).toBe("b");
    expect(result.current.data.athlete).toBeUndefined();
    expect(result.current.data.benchmarks).toBeUndefined();
    expect(result.current.data.recent).toBeUndefined();
    expect(result.current.data.dates).toEqual(full.dates);
  });

  it("keeping the event keeps the other steps", () => {
    const { result } = setup(full);
    act(() => {
      result.current.save("goal", { eventId: "a", goalSeconds: 200 });
    });
    expect(result.current.data.athlete).toEqual(full.athlete);
  });

  it("reset empties everything", () => {
    const { result } = setup(full);
    act(() => {
      result.current.reset();
    });
    expect(result.current.data).toEqual({});
  });

  it("firstIncompleteStep walks the steps in order", () => {
    expect(firstIncompleteStep({})).toBe("goal");
    expect(firstIncompleteStep({ goal: full.goal })).toBe("dates");
    expect(
      firstIncompleteStep({
        goal: full.goal,
        dates: full.dates,
        hours: full.hours,
      }),
    ).toBe("athlete");
    expect(firstIncompleteStep(full)).toBe("review");
  });
});
