import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "../../test/render";

const marathon = {
  goal: { eventId: "synthetic-marathon", goalSeconds: 12000 },
  dates: { start: "2027-01-04", race: "2027-04-25" },
  hours: { ceiling: 10 },
  athlete: { gender: "male" as const, ageGroup: "30-34" },
  benchmarks: { run: { kind: "5k" as const, seconds: 1260 } },
};

describe("recent step", () => {
  it("recent step shows one input per sport in the event", async () => {
    renderApp("/setup/recent", { wizard: marathon });
    expect(
      await screen.findByLabelText("Run hours per week"),
    ).toBeInTheDocument();
    expect(
      screen.queryByLabelText("Swim hours per week"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByLabelText("Bike hours per week"),
    ).not.toBeInTheDocument();
  });

  it("rejects negative hours and proceeds to review with valid ones", async () => {
    const { user } = renderApp("/setup/recent", { wizard: marathon });
    const input = await screen.findByLabelText("Run hours per week");
    await user.type(input, "-1");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByText("Enter 0 or more hours"),
    ).toBeInTheDocument();
    await user.clear(input);
    await user.type(input, "3.5");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByRole("heading", { name: "Review" }),
    ).toBeInTheDocument();
  });
});
