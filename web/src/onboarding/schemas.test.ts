import { describe, expect, it } from "vitest";
import {
  athleteFormSchema,
  datesFormSchema,
  goalFormSchema,
  hoursFormSchema,
} from "./schemas";

describe("schemas", () => {
  it("goal", () => {
    expect(
      goalFormSchema.safeParse({ eventId: "x", goalTime: "7:00:00" }).success,
    ).toBe(true);
    expect(
      goalFormSchema.safeParse({ eventId: "", goalTime: "7:00:00" }).success,
    ).toBe(false);
    expect(
      goalFormSchema.safeParse({ eventId: "x", goalTime: "7h" }).success,
    ).toBe(false);
  });
  it("dates", () => {
    const ok = (start: string, race: string) =>
      datesFormSchema.safeParse({ start, race }).success;
    expect(ok("2027-01-04", "2027-01-11")).toBe(true); // 7 days
    expect(ok("2027-01-04", "2027-01-10")).toBe(false); // 6 days
    expect(ok("2027-01-04", "2028-01-03")).toBe(true); // 364 days
    expect(ok("2027-01-04", "2028-01-04")).toBe(false); // 365 days
    expect(ok("2027-13-04", "2027-04-25")).toBe(false);
    expect(ok("", "")).toBe(false);
  });
  it("hours", () => {
    expect(hoursFormSchema.safeParse({ ceiling: 40 }).success).toBe(true);
    expect(hoursFormSchema.safeParse({ ceiling: 0 }).success).toBe(false);
    expect(hoursFormSchema.safeParse({ ceiling: Number.NaN }).success).toBe(
      false,
    );
  });
  it("athlete", () => {
    expect(
      athleteFormSchema.safeParse({ gender: "female", ageGroup: "30-34" })
        .success,
    ).toBe(true);
    expect(
      athleteFormSchema.safeParse({ gender: "", ageGroup: "30-34" }).success,
    ).toBe(false);
  });
});
