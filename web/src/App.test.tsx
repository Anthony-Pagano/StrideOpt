import { render, screen, within } from "@testing-library/react";
import { afterEach, expect, expectTypeOf, it, vi } from "vitest";
import App from "./App";
import type { PlanResult, PlanRun, Profile, Sport } from "./api/types";

it("shows the app name and subtitle", () => {
  render(<App />);
  expect(screen.getByText("StrideOpt")).toBeInTheDocument();
  expect(screen.getByText("Endurance training optimiser")).toBeInTheDocument();
});

afterEach(() => {
  vi.unstubAllEnvs();
});

it("shows the demo notice on every page in mock mode", () => {
  vi.stubEnv("VITE_USE_MOCK", "true");
  window.history.pushState({}, "", "/no-such-page");
  render(<App />);
  const notice = screen.getByRole("complementary", { name: "Demo notice" });
  expect(notice).toHaveTextContent(
    "Demo: plans here are real optimiser output for sample athletes, precomputed; the " +
      "optimiser does not run on your answers. To run it yourself, see",
  );
  const link = within(notice).getByRole("link", { name: "“Run it” in the README on GitHub" });
  expect(link).toHaveAttribute("href", "https://github.com/Anthony-Pagano/StrideOpt#run-it");
  expect(link).toHaveAttribute("target", "_blank");
  expect(link).toHaveAttribute("rel", "noreferrer");
  expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  window.history.pushState({}, "", "/");
});

it.each([["false"], [""]])("shows no demo notice when VITE_USE_MOCK is %j", (value) => {
  vi.stubEnv("VITE_USE_MOCK", value);
  render(<App />);
  expect(screen.queryByRole("complementary", { name: "Demo notice" })).not.toBeInTheDocument();
  expect(screen.getByText("StrideOpt")).toBeInTheDocument();
});

it("shows no demo notice in sync mode without the mock", () => {
  vi.stubEnv("VITE_API_MODE", "sync");
  vi.stubEnv("VITE_USE_MOCK", "false");
  render(<App />);
  expect(screen.queryByRole("complementary", { name: "Demo notice" })).not.toBeInTheDocument();
  expect(screen.queryByText(/^Demo:/)).not.toBeInTheDocument();
});

it("types.ts exposes the generated shapes", () => {
  expectTypeOf<Profile["gender"]>().toEqualTypeOf<"male" | "female">();
  expectTypeOf<Sport>().toEqualTypeOf<"swim" | "bike" | "run" | "brick" | "rest">();
  expectTypeOf<PlanRun>().toEqualTypeOf<{ goal_event_id: string; result: PlanResult }>();
});
