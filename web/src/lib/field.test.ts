import { describe, expect, it } from "vitest";
import { fieldSentence } from "./field";

const synthetic = {
  field_source: "synthetic fixture — not real data",
  field_synthetic: true,
  field_races: 1,
  field_years: "2025",
};

describe("fieldSentence", () => {
  it("states a synthetic field without its count or source", () => {
    expect(fieldSentence(synthetic)).toBe(
      "Compared against a synthetic field of finishers, not real race results.",
    );
  });

  it("states a real field's race count, years and source", () => {
    expect(
      fieldSentence({
        field_source: "Example results archive",
        field_synthetic: false,
        field_races: 13,
        field_years: "2015,2016",
      }),
    ).toBe(
      "Compared against results from 13 races (2015, 2016). Source: Example results archive.",
    );
  });

  it("uses the singular for one race and does not double a source's full stop", () => {
    expect(
      fieldSentence({
        field_source: "Example archive.",
        field_synthetic: false,
        field_races: 1,
        field_years: "2019",
      }),
    ).toBe("Compared against results from 1 race (2019). Source: Example archive.");
  });

  it("says nothing when the type has no field", () => {
    expect(
      fieldSentence({
        field_source: "",
        field_synthetic: false,
        field_races: 0,
        field_years: "",
      }),
    ).toBeNull();
  });
});
