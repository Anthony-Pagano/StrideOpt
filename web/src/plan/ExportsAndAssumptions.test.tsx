import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiBaseUrl, downloadExport } from "../api/client";
import { createHandlers } from "../mocks/handlers";
import { SAMPLE_PLAN } from "../test/samplePlans";
import { mockServer } from "../mocks/server";
import { ExportButtons } from "./ExportButtons";
import { ModelAssumptions } from "./ModelAssumptions";

const BASE = apiBaseUrl();
let clock = 0;

describe("ExportButtons", () => {
  let saved: string[];

  beforeEach(() => {
    saved = [];
    clock = 1_000_000;
    mockServer.use(...createHandlers({ baseUrl: BASE, now: () => clock }));
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click(
      this: HTMLAnchorElement,
    ) {
      saved.push(this.download);
    });
  });
  afterEach(() => {
    vi.restoreAllMocks();
  });

  async function jobId(): Promise<string> {
    const res = await fetch(`${BASE}/api/plans`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        goal_event_id: "ironman_70_3",
        goal_time_seconds: 25200,
        block_start_date: "2027-01-04",
        race_date: "2027-04-25",
        weekly_hours_ceiling: 10,
        gender: "female",
        age_group: "35-39",
        benchmarks: {
          bike: { ftp_watts: 250, twenty_min_power_watts: null },
          run: { five_k_seconds: 1260, ten_k_seconds: null },
          swim: { css_400_seconds: 400, css_200_seconds: 190 },
        },
        recent_weekly_hours: { swim: 1.5, bike: 4, run: 3 },
      }),
    });
    const body = (await res.json()) as { job_id: string };
    clock += 10_000;
    return body.job_id;
  }

  it("Download CSV calls the export endpoint and saves strideopt-plan-<id>.csv", async () => {
    const id = await jobId();
    const user = userEvent.setup();
    render(<ExportButtons download={(kind) => downloadExport(id, kind)} />);
    await user.click(screen.getByRole("button", { name: "Download CSV" }));
    await vi.waitFor(() => {
      expect(saved).toEqual([`strideopt-plan-${id}.csv`]);
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    // The file is saved before the button's busy state is cleared: wait for that too.
    await vi.waitFor(() => {
      expect(screen.getByRole("button", { name: "Download CSV" })).toBeEnabled();
    });
  });

  it("an export error shows a readable alert and clears on the next attempt", async () => {
    const id = await jobId();
    mockServer.use(
      http.get(`${BASE}/api/plans/${id}/export.csv`, () =>
        HttpResponse.json({ detail: "plan is not finished" }, { status: 409 }),
      ),
    );
    const user = userEvent.setup();
    render(<ExportButtons download={(kind) => downloadExport(id, kind)} />);
    await user.click(screen.getByRole("button", { name: "Download CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("plan is not finished");
    expect(saved).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Download calendar (.ics)" }));
    await vi.waitFor(() => {
      expect(saved).toEqual([`strideopt-plan-${id}.ics`]);
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("each button is disabled only while its own download runs", async () => {
    const id = await jobId();
    let releaseCsv: () => void = () => {};
    let releaseIcs: () => void = () => {};
    const csvGate = new Promise<void>((resolve) => {
      releaseCsv = resolve;
    });
    const icsGate = new Promise<void>((resolve) => {
      releaseIcs = resolve;
    });
    mockServer.use(
      http.get(`${BASE}/api/plans/${id}/export.csv`, async () => {
        await csvGate;
        return new HttpResponse("a,b\n", { headers: { "Content-Type": "text/csv" } });
      }),
      http.get(`${BASE}/api/plans/${id}/export.ics`, async () => {
        await icsGate;
        return new HttpResponse("BEGIN:VCALENDAR\n", {
          headers: { "Content-Type": "text/calendar" },
        });
      }),
    );
    const user = userEvent.setup();
    render(<ExportButtons download={(kind) => downloadExport(id, kind)} />);
    const csv = screen.getByRole("button", { name: "Download CSV" });
    const ics = screen.getByRole("button", { name: "Download calendar (.ics)" });
    await user.click(csv);
    expect(csv).toBeDisabled();
    expect(ics).toBeEnabled();
    await user.click(ics);
    expect(csv).toBeDisabled();
    expect(ics).toBeDisabled();
    releaseIcs();
    await vi.waitFor(() => {
      expect(ics).toBeEnabled();
    });
    expect(csv).toBeDisabled();
    releaseCsv();
    await vi.waitFor(() => {
      expect(csv).toBeEnabled();
    });
  });
});

describe("ModelAssumptions", () => {
  it("is collapsed by default and lists every provenance row", () => {
    const rows = SAMPLE_PLAN.model_provenance;
    const { container } = render(<ModelAssumptions rows={rows} />);
    const details = container.querySelector("details");
    expect(details).not.toHaveAttribute("open");
    expect(screen.getByText("Model assumptions")).toBeInTheDocument();
    expect(
      screen.getByText("For transparency about the model; not needed to follow your plan."),
    ).toBeInTheDocument();
    const table = screen.getByRole("table");
    for (const name of ["Parameter", "Value", "Status", "Source"]) {
      expect(within(table).getByRole("columnheader", { name })).toBeInTheDocument();
    }
    expect(within(table).getAllByRole("row")).toHaveLength(rows.length + 1);
    for (const row of rows) {
      expect(within(table).getByText(row.parameter)).toBeInTheDocument();
    }
    expect(
      within(table).getByText('{"ironman_70_3":0.88,"marathon":0.9}'),
    ).toBeInTheDocument();
    expect(within(table).getByText("0.95")).toBeInTheDocument();
  });

  it("states the race's field when given one, and nothing otherwise", () => {
    const sentence = "Compared against a synthetic field of finishers, not real race results.";
    const { container, rerender } = render(
      <ModelAssumptions rows={SAMPLE_PLAN.model_provenance} field={sentence} />,
    );
    const details = container.querySelector("details");
    expect(details).not.toBeNull();
    expect(details).toHaveTextContent(sentence);
    rerender(<ModelAssumptions rows={SAMPLE_PLAN.model_provenance} field={null} />);
    expect(screen.queryByText(/^Compared against/)).not.toBeInTheDocument();
  });

  it("the scrollable table is a focusable, named region", () => {
    render(<ModelAssumptions rows={SAMPLE_PLAN.model_provenance} />);
    const region = screen.getByRole("region", {
      name: "Model assumptions table",
      hidden: true,
    });
    expect(region).toHaveAttribute("tabindex", "0");
    expect(within(region).getByRole("table", { hidden: true })).toBeInTheDocument();
  });
});
