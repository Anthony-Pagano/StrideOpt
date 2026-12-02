import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "../test/render";

describe("routes", () => {
  it("/ lands on the goal step", async () => {
    renderApp("/");
    expect(
      await screen.findByRole("heading", { name: "Your goal" }),
    ).toBeInTheDocument();
  });

  it("/plans/:jobId renders the plan job route", async () => {
    renderApp("/plans/abc");
    expect(
      await screen.findByRole("heading", { name: "Plan not found" }),
    ).toBeInTheDocument();
  });

  it("/nope shows Page not found with a link to start", async () => {
    renderApp("/nope");
    expect(await screen.findByText("Page not found")).toBeInTheDocument();
    expect(screen.getByRole("link")).toHaveAttribute("href", "/setup/goal");
  });
});
