import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { mockServer } from "../../mocks/server";
import { renderApp } from "../../test/render";
import type { WizardData } from "../state";

const marathon: Partial<WizardData> = {
  goal: { eventId: "synthetic-marathon", goalSeconds: 12000 },
  dates: { start: "2027-01-04", race: "2027-04-25" },
  hours: { ceiling: 10 },
  athlete: { gender: "male", ageGroup: "30-34" },
  benchmarks: { run: { kind: "5k", seconds: 1260 } },
};

const steps = [
  {
    name: "goal",
    route: "/setup/goal",
    wizard: undefined,
    api: "*/api/events",
    field: "Goal time",
    type: "7:00:00",
  },
  {
    name: "athlete",
    route: "/setup/athlete",
    wizard: marathon,
    api: "*/api/events/:id/strata",
    field: null,
    type: "",
  },
  {
    name: "benchmarks",
    route: "/setup/benchmarks",
    wizard: marathon,
    api: "*/api/events",
    field: "Run time",
    type: "21:00",
  },
  {
    name: "recent",
    route: "/setup/recent",
    wizard: marathon,
    api: "*/api/events",
    field: "Run hours per week",
    type: "3.5",
  },
] as const;

describe("clock inputs", () => {
  it("goal time does not force the digits-only keypad (no colon on iOS)", async () => {
    renderApp("/setup/goal");
    expect(await screen.findByLabelText("Goal time")).not.toHaveAttribute(
      "inputmode",
      "numeric",
    );
  });

  it("benchmark time inputs do not force the digits-only keypad", async () => {
    renderApp("/setup/benchmarks", {
      wizard: {
        ...marathon,
        goal: { eventId: "synthetic-703", goalSeconds: 25200 },
      },
    });
    for (const label of ["Run time", "400 m time", "200 m time"]) {
      expect(await screen.findByLabelText(label)).not.toHaveAttribute(
        "inputmode",
        "numeric",
      );
    }
  });
});

describe.each(steps)("$name step load states", (step) => {
  it("keeps the form and typed value when a background refetch fails", async () => {
    const { user, queryClient } = renderApp(step.route, {
      wizard: step.wizard,
    });
    if (step.field === null) {
      await user.selectOptions(await screen.findByLabelText("Gender"), "female");
    } else {
      const input = await screen.findByLabelText(step.field);
      await user.clear(input);
      await user.type(input, step.type);
    }
    mockServer.use(http.get(step.api, () => HttpResponse.error()));
    await queryClient.refetchQueries();
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    if (step.field === null) {
      expect(screen.getByLabelText("Gender")).toHaveValue("female");
    } else {
      expect(screen.getByLabelText(step.field)).toHaveDisplayValue(step.type);
    }
  });

  it("Try again recovers from a failed first load", async () => {
    mockServer.use(
      http.get(step.api, () => HttpResponse.error(), { once: true }),
    );
    const { user } = renderApp(step.route, { wizard: step.wizard });
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByLabelText(step.field ?? "Gender"),
    ).toBeInTheDocument();
  });
});
