import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { EventSummary } from "../../api/types";
import { MOCK_EVENTS } from "../../mocks/data";
import { mockServer } from "../../mocks/server";
import { renderApp } from "../../test/render";

const SYNTHETIC =
  "Compared against a synthetic field of finishers, not real race results.";

function listEvents(events: EventSummary[]) {
  mockServer.use(http.get("*/api/events", () => HttpResponse.json(events)));
}

function race(id: string): EventSummary {
  const found = MOCK_EVENTS.find((e) => e.id === id);
  if (!found) throw new Error(`no mock event ${id}`);
  return found;
}

describe("goal step race picker", () => {
  it("lists the generic races by name, none called Synthetic", async () => {
    renderApp("/setup/goal");
    const select = await screen.findByLabelText("Goal race");
    const names = within(select)
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(names).toEqual([
      "Select a race",
      "10 km",
      "Half marathon",
      "70.3 triathlon",
      "Marathon",
    ]);
    expect(names.some((n) => n.includes("Synthetic"))).toBe(false);
    expect(
      within(select).getByRole("group", { name: "By distance" }),
    ).toBeInTheDocument();
  });

  it("states no field until a race is chosen, then the synthetic field, tied to the select", async () => {
    const { user } = renderApp("/setup/goal");
    const select = await screen.findByLabelText("Goal race");
    expect(screen.queryByText(SYNTHETIC)).not.toBeInTheDocument();
    await user.selectOptions(select, "ironman_70_3");
    const sentence = screen.getByText(SYNTHETIC);
    expect(select.getAttribute("aria-describedby")).toContain(sentence.id);
  });

  it("states a real field with its race count, years and source", async () => {
    listEvents([
      {
        ...race("marathon"),
        field_source: "Example results archive",
        field_synthetic: false,
        field_races: 13,
        field_years: "2015,2016",
      },
    ]);
    const { user } = renderApp("/setup/goal");
    await user.selectOptions(await screen.findByLabelText("Goal race"), "marathon");
    expect(
      screen.getByText(
        "Compared against results from 13 races (2015, 2016). Source: Example results archive.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(SYNTHETIC)).not.toBeInTheDocument();
  });

  it("states nothing for a race whose type has no field", async () => {
    listEvents([
      {
        ...race("10k"),
        field_source: "",
        field_synthetic: false,
        field_races: 0,
        field_years: "",
      },
    ]);
    const { user } = renderApp("/setup/goal");
    const select = await screen.findByLabelText("Goal race");
    await user.selectOptions(select, "10k");
    expect(screen.queryByText(/^Compared against/)).not.toBeInTheDocument();
    expect(select).not.toHaveAttribute("aria-describedby");
  });

  it("says it is showing specific races when the server lists no generic ones", async () => {
    listEvents([
      {
        ...race("ironman_70_3"),
        id: "some-703",
        name: "Some 70.3",
        location: "Somewhere",
        generic: false,
      },
    ]);
    renderApp("/setup/goal");
    const select = await screen.findByLabelText("Goal race");
    expect(
      within(select).getByRole("group", { name: "Specific races" }),
    ).toBeInTheDocument();
    expect(
      within(select).queryByRole("group", { name: "By distance" }),
    ).not.toBeInTheDocument();
    expect(within(select).getByRole("option", { name: "Some 70.3" })).toBeInTheDocument();
  });

  it("explains that the server has no races when the list is empty", async () => {
    listEvents([]);
    renderApp("/setup/goal");
    expect(
      await screen.findByText(
        "The StrideOpt API lists no races, so there is nothing to plan for yet.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByLabelText("Goal race")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("clears a saved race the server no longer lists, without an error", async () => {
    const { user } = renderApp("/setup/goal", {
      wizard: { goal: { eventId: "synthetic-703", goalSeconds: 25200 } },
    });
    const select = await screen.findByLabelText("Goal race");
    expect(select).toHaveValue("");
    expect(
      within(select).getByRole<HTMLOptionElement>("option", {
        name: "Select a race",
      }).selected,
    ).toBe(true);
    expect(screen.getByLabelText("Goal time")).toHaveValue("7:00:00");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText(/^Compared against/)).not.toBeInTheDocument();

    await user.selectOptions(select, "ironman_70_3");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(
      await screen.findByRole("heading", { name: "Training block" }),
    ).toBeInTheDocument();
  });

  it("asks for a race when the saved one is gone and Next is pressed", async () => {
    const { user } = renderApp("/setup/goal", {
      wizard: { goal: { eventId: "synthetic-703", goalSeconds: 25200 } },
    });
    await screen.findByLabelText("Goal race");
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByLabelText("Goal race")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    expect(
      screen.getByRole("heading", { name: "Your goal" }),
    ).toBeInTheDocument();
  });
});
