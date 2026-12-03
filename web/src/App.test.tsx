import { render, screen } from "@testing-library/react";
import { afterEach, expect, expectTypeOf, it, vi } from "vitest";
import App from "./App";
import type { Profile, Sport } from "./api/types";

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
    "Demo: plans here are fixed samples from a mock API, not the optimiser's output.",
  );
  expect(notice).toHaveTextContent("see “Run it” in the project README");
  expect(screen.getByRole("heading", { name: "Page not found" })).toBeInTheDocument();
  window.history.pushState({}, "", "/");
});

it.each([["false"], [""]])("shows no demo notice when VITE_USE_MOCK is %j", (value) => {
  vi.stubEnv("VITE_USE_MOCK", value);
  render(<App />);
  expect(screen.queryByRole("complementary", { name: "Demo notice" })).not.toBeInTheDocument();
  expect(screen.getByText("StrideOpt")).toBeInTheDocument();
});

it("types.ts exposes the generated shapes", () => {
  expectTypeOf<Profile["gender"]>().toEqualTypeOf<"male" | "female">();
  expectTypeOf<Sport>().toEqualTypeOf<"swim" | "bike" | "run" | "brick" | "rest">();
});
