import { describe, expect, it } from "vitest";
import {
  addDays,
  daysBetween,
  formatDay,
  formatShortDate,
  isIsoDate,
  mondayOf,
  weekdayIndex,
} from "./dates";

describe("dates", () => {
  it("formats days without relying on locale output", () => {
    expect(formatDay("2027-01-04")).toBe("Mon 4 Jan");
    expect(formatDay("2027-12-26")).toBe("Sun 26 Dec");
    expect(formatShortDate("2027-01-04")).toBe("4 Jan");
  });
  it("adds days across month and leap boundaries", () => {
    expect(addDays("2027-02-28", 1)).toBe("2027-03-01");
    expect(addDays("2028-02-28", 1)).toBe("2028-02-29");
    expect(addDays("2027-01-04", -4)).toBe("2026-12-31");
  });
  it("counts days between dates across DST", () => {
    expect(daysBetween("2027-01-04", "2027-04-25")).toBe(111);
    expect(daysBetween("2027-04-25", "2027-01-04")).toBe(-111);
  });
  it("finds weekday index and Monday", () => {
    expect(mondayOf("2027-01-06")).toBe("2027-01-04");
    expect(mondayOf("2027-01-04")).toBe("2027-01-04");
    expect(mondayOf("2027-01-10")).toBe("2027-01-04");
    expect(weekdayIndex("2027-01-10")).toBe(6);
    expect(weekdayIndex("2027-01-04")).toBe(0);
  });
  it("validates ISO dates", () => {
    expect(isIsoDate("2027-02-30")).toBe(false);
    expect(isIsoDate("2028-02-29")).toBe(true);
    expect(isIsoDate("2027-2-3")).toBe(false);
    expect(isIsoDate("")).toBe(false);
    expect(isIsoDate("2027-13-01")).toBe(false);
  });
});
