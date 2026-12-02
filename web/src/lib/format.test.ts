import { describe, expect, it } from "vitest";
import {
  formatClock,
  formatHeaderTime,
  formatHours,
  formatMinutes,
  formatSegmentDuration,
  parseClock,
} from "./format";

describe("parseClock", () => {
  it("parses h:mm:ss, mm:ss and m:ss", () => {
    expect(parseClock("7:00:00")).toBe(25200);
    expect(parseClock("21:00")).toBe(1260);
    expect(parseClock("4:05")).toBe(245);
    expect(parseClock(" 1:30:15 ")).toBe(5415);
    expect(parseClock("90:00")).toBe(5400);
  });
  it("rejects invalid input", () => {
    expect(parseClock("7:60:00")).toBeNull();
    expect(parseClock("7:00:60")).toBeNull();
    expect(parseClock("7:5:00")).toBeNull();
    expect(parseClock("4:5")).toBeNull();
    expect(parseClock("4:60")).toBeNull();
    expect(parseClock("abc")).toBeNull();
    expect(parseClock("")).toBeNull();
    expect(parseClock("   ")).toBeNull();
    expect(parseClock("0:00")).toBeNull();
    expect(parseClock("0:00:00")).toBeNull();
    expect(parseClock("1:2:3:4")).toBeNull();
  });
});

describe("formatters", () => {
  it("formats header time to the nearest minute", () => {
    expect(formatHeaderTime(25080)).toBe("6:58");
    expect(formatHeaderTime(25229)).toBe("7:00");
  });
  it("formats clock", () => {
    expect(formatClock(25220)).toBe("7:00:20");
    expect(formatClock(59.6)).toBe("0:01:00");
  });
  it("formats minutes", () => {
    expect(formatMinutes(45)).toBe("45 min");
    expect(formatMinutes(90)).toBe("1 h 30 min");
    expect(formatMinutes(120)).toBe("2 h");
  });
  it("formats segment durations", () => {
    expect(formatSegmentDuration(240)).toBe("4:00");
    expect(formatSegmentDuration(3900)).toBe("1:05:00");
  });
  it("formats hours", () => {
    expect(formatHours(450)).toBe("7.5");
    expect(formatHours(600)).toBe("10");
  });
});
