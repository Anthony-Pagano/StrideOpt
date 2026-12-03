import { describe, expect, it } from "vitest";
import { fieldSentence, formatYears } from "./field";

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
      "Compared against results from 13 races (2015–2016). Source: Example results archive.",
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

describe("formatYears", () => {
  it("shows contiguous years as a range", () => {
    expect(formatYears("2002,2003,2004,2005")).toBe("2002–2005");
    expect(formatYears("2015,2016")).toBe("2015–2016");
  });

  it("shows other years as ranges and single years, in order", () => {
    expect(formatYears("2019,2015,2016,2017")).toBe("2015–2017, 2019");
    expect(formatYears("2010,2012,2013,2020")).toBe("2010, 2012–2013, 2020");
    expect(formatYears("2025")).toBe("2025");
  });

  it("shows a value that is not a list of years as stored", () => {
    expect(formatYears("2020s")).toBe("2020s");
    expect(formatYears("2019,unknown")).toBe("2019,unknown");
    expect(formatYears("")).toBe("");
  });

  it("states a real field's non-contiguous years in the sentence", () => {
    expect(
      fieldSentence({
        field_source: "Archive",
        field_synthetic: false,
        field_races: 4,
        field_years: "2015,2016,2017,2019",
      }),
    ).toBe("Compared against results from 4 races (2015–2017, 2019). Source: Archive.");
  });
});
