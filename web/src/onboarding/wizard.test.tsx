import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { mockServer } from "../mocks/server";
import { renderApp } from "../test/render";

const goal = { eventId: "synthetic-703", goalSeconds: 25200 };
const dates = { start: "2027-01-04", race: "2027-04-25" };

describe("goal step", () => {
  it("lists events, saves eventId + goal seconds, then moves to dates", async () => {
    const { user } = renderApp("/setup/goal");
    expect(
      screen.getByRole("heading", { name: "Your goal" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Step 1 of 7")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Back" }),
    ).not.toBeInTheDocument();
    await user.selectOptions(
      await screen.findByLabelText("Goal race"),
      "synthetic-703",
    );
    await user.type(screen.getByLabelText("Goal time"), "7:00:00");
    expect(screen.getByText("h:mm:ss, e.g. 7:00:00")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByRole("heading", { name: "Training block" }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByLabelText("Goal time")).toHaveValue("7:00:00");
    expect(screen.getByLabelText("Goal race")).toHaveValue("synthetic-703");
  });

  it("shows the time-format error and focuses the field on bad input", async () => {
    const { user } = renderApp("/setup/goal");
    await user.selectOptions(
      await screen.findByLabelText("Goal race"),
      "synthetic-703",
    );
    await user.type(screen.getByLabelText("Goal time"), "abc");
    await user.click(screen.getByRole("button", { name: "Next" }));
    const field = screen.getByLabelText("Goal time");
    const msg = await screen.findByText(
      "Enter a time as h:mm:ss, e.g. 7:00:00",
    );
    await waitFor(() => {
      expect(field).toHaveFocus();
    });
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(field.getAttribute("aria-describedby")).toContain(msg.id);
  });

  it("shows a readable alert when /api/events fails", async () => {
    mockServer.use(http.get("*/api/events", () => HttpResponse.error()));
    renderApp("/setup/goal");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Can't reach the StrideOpt API/,
    );
  });
});

describe("dates step", () => {
  it("shows '15 weeks 6 days' for 2027-01-04 to 2027-04-25", async () => {
    const { user } = renderApp("/setup/dates", { wizard: { goal } });
    await user.type(screen.getByLabelText("Block start"), "2027-01-04");
    await user.type(screen.getByLabelText("Race date"), "2027-04-25");
    expect(await screen.findByText("15 weeks 6 days")).toBeInTheDocument();
  });

  it("uses singular and exact-week forms", async () => {
    const { user } = renderApp("/setup/dates", { wizard: { goal } });
    await user.type(screen.getByLabelText("Block start"), "2027-01-04");
    await user.type(screen.getByLabelText("Race date"), "2027-01-12");
    expect(await screen.findByText("1 week 1 day")).toBeInTheDocument();
    await user.clear(screen.getByLabelText("Race date"));
    await user.type(screen.getByLabelText("Race date"), "2027-04-26");
    expect(await screen.findByText("16 weeks")).toBeInTheDocument();
  });

  it("rejects a 400-day block with the 1-52 weeks message", async () => {
    const { user } = renderApp("/setup/dates", { wizard: { goal } });
    await user.type(screen.getByLabelText("Block start"), "2027-01-04");
    await user.type(screen.getByLabelText("Race date"), "2028-02-08");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByText("The block must be between 1 and 52 weeks"),
    ).toBeInTheDocument();
  });

  it("rejects a race before the start", async () => {
    const { user } = renderApp("/setup/dates", { wizard: { goal } });
    await user.type(screen.getByLabelText("Block start"), "2027-04-25");
    await user.type(screen.getByLabelText("Race date"), "2027-01-04");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByText("The race must be after the block start"),
    ).toBeInTheDocument();
  });
});

describe("hours step", () => {
  it("rejects 41 and shows the ceiling hint", async () => {
    const { user } = renderApp("/setup/hours", { wizard: { goal, dates } });
    expect(
      screen.getByText("This is a ceiling. Your plan may use less."),
    ).toBeInTheDocument();
    await user.type(screen.getByLabelText("Weekly hours ceiling"), "41");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByText("At most 40 hours a week"),
    ).toBeInTheDocument();
  });

  it("accepts half hours and moves to the athlete step", async () => {
    const { user } = renderApp("/setup/hours", { wizard: { goal, dates } });
    await user.type(screen.getByLabelText("Weekly hours ceiling"), "9.5");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByRole("heading", { name: "About you" }),
    ).toBeInTheDocument();
  });
});

describe("athlete step", () => {
  it("offers strata from the chosen event", async () => {
    const { user } = renderApp("/setup/athlete", {
      wizard: { goal, dates, hours: { ceiling: 10 } },
    });
    expect(screen.getByText(/loading/i)).toBeInTheDocument();
    const age = await screen.findByLabelText("Age group");
    expect(screen.getByRole("option", { name: "18-24" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "70+" })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Gender"), "female");
    await user.selectOptions(age, "30-34");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByRole("heading", { name: "Benchmarks" }),
    ).toBeInTheDocument();
  });

  it("shows an alert when strata fail to load", async () => {
    mockServer.use(
      http.get("*/api/events/:id/strata", () => HttpResponse.error()),
    );
    renderApp("/setup/athlete", {
      wizard: { goal, dates, hours: { ceiling: 10 } },
    });
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});

describe("navigation", () => {
  it("Back returns to the previous step with values kept", async () => {
    const { user } = renderApp("/setup/hours", { wizard: { goal, dates } });
    await user.type(screen.getByLabelText("Weekly hours ceiling"), "12");
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(
      await screen.findByRole("heading", { name: "Training block" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Block start")).toHaveValue("2027-01-04");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByLabelText("Weekly hours ceiling")).toHaveValue(
      12,
    );
  });

  it("Back drops invalid values without errors", async () => {
    const { user } = renderApp("/setup/hours", { wizard: { goal, dates } });
    await user.type(screen.getByLabelText("Weekly hours ceiling"), "99");
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(
      await screen.findByRole("heading", { name: "Training block" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("focus moves to the step heading on each step change", async () => {
    const { user } = renderApp("/setup/hours", { wizard: { goal, dates } });
    expect(screen.getByRole("heading", { name: "Weekly hours" })).toHaveFocus();
    await user.type(screen.getByLabelText("Weekly hours ceiling"), "10");
    await user.click(screen.getByRole("button", { name: "Next" }));
    const h = await screen.findByRole("heading", { name: "About you" });
    await waitFor(() => {
      expect(h).toHaveFocus();
    });
    // Let the age groups load first: the layout remounts when they arrive.
    await screen.findByLabelText("Age group");
    await user.click(screen.getByRole("button", { name: "Back" }));
    const h2 = await screen.findByRole("heading", { name: "Weekly hours" });
    await waitFor(() => {
      expect(h2).toHaveFocus();
    });
  });

  it("opening /setup/benchmarks with only goal filled redirects to /setup/dates", async () => {
    renderApp("/setup/benchmarks", { wizard: { goal } });
    expect(
      await screen.findByRole("heading", { name: "Training block" }),
    ).toBeInTheDocument();
  });

  it("an unknown step redirects to the first incomplete step", async () => {
    renderApp("/setup/nope", { wizard: { goal } });
    expect(
      await screen.findByRole("heading", { name: "Training block" }),
    ).toBeInTheDocument();
  });

  it("later steps render their placeholder heading when reachable", async () => {
    renderApp("/setup/recent", {
      wizard: {
        goal,
        dates,
        hours: { ceiling: 10 },
        athlete: { gender: "male", ageGroup: "30-34" },
        benchmarks: {},
        recent: {},
      },
    });
    expect(
      await screen.findByRole("heading", { name: "Recent training" }),
    ).toBeInTheDocument();
  });
});
