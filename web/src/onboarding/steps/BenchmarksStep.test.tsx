import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "../../test/render";

const wizard = (eventId: string) => ({
  goal: { eventId, goalSeconds: 25200 },
  dates: { start: "2027-01-04", race: "2027-04-25" },
  hours: { ceiling: 10 },
  athlete: { gender: "male" as const, ageGroup: "30-34" },
});

describe("benchmarks step", () => {
  it("benchmarks step shows only the sports in the event", async () => {
    renderApp("/setup/benchmarks", { wizard: wizard("synthetic-marathon") });
    expect(
      await screen.findByRole("group", { name: "Run" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("group", { name: "Bike" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("group", { name: "Swim" }),
    ).not.toBeInTheDocument();
  });

  it("rejects t400 < 2×t200 with the exact message", async () => {
    const { user } = renderApp("/setup/benchmarks", {
      wizard: wizard("synthetic-703"),
    });
    await user.type(await screen.findByLabelText("400 m time"), "3:00");
    await user.type(screen.getByLabelText("200 m time"), "2:00");
    await user.click(screen.getByLabelText("I don't have a bike benchmark"));
    await user.click(screen.getByLabelText("I don't have a run benchmark"));
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByText(
        "Your 400 m time must be at least twice your 200 m time.",
      ),
    ).toBeInTheDocument();
  });

  it("requires at least one benchmark", async () => {
    const { user } = renderApp("/setup/benchmarks", {
      wizard: wizard("synthetic-703"),
    });
    await user.click(
      await screen.findByLabelText("I don't have a bike benchmark"),
    );
    await user.click(screen.getByLabelText("I don't have a run benchmark"));
    await user.click(screen.getByLabelText("I don't have a swim benchmark"));
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByText("Enter at least one benchmark"),
    ).toBeInTheDocument();
  });

  it("saves valid benchmarks and moves to recent training", async () => {
    const { user } = renderApp("/setup/benchmarks", {
      wizard: wizard("synthetic-marathon"),
    });
    await user.type(await screen.findByLabelText("Run time"), "21:00");
    await user.click(screen.getByLabelText("5 km"));
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByRole("heading", { name: "Recent training" }),
    ).toBeInTheDocument();
  });

  it("shows a field error for a bad run time", async () => {
    const { user } = renderApp("/setup/benchmarks", {
      wizard: wizard("synthetic-marathon"),
    });
    await user.type(await screen.findByLabelText("Run time"), "abc");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByText("Enter a time as mm:ss or h:mm:ss"),
    ).toBeInTheDocument();
  });
});
