import { render, screen } from "@testing-library/react";
import { expect, expectTypeOf, it } from "vitest";
import App from "./App";
import type { Profile, Sport } from "./api/types";

it("shows the app name and subtitle", () => {
  render(<App />);
  expect(screen.getByText("StrideOpt")).toBeInTheDocument();
  expect(screen.getByText("Endurance training optimiser")).toBeInTheDocument();
});

it("types.ts exposes the generated shapes", () => {
  expectTypeOf<Profile["gender"]>().toEqualTypeOf<"male" | "female">();
  expectTypeOf<Sport>().toEqualTypeOf<"swim" | "bike" | "run" | "brick" | "rest">();
});
