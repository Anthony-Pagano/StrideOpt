import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ApiError } from "../api/client";
import { ErrorAlert } from "./ErrorAlert";

it("shows an ApiError message in an alert", () => {
  render(<ErrorAlert error={new ApiError("The server had a problem. Please try again.", 500)} />);
  expect(screen.getByRole("alert")).toHaveTextContent("The server had a problem. Please try again.");
});

it("shows a generic message for anything else", () => {
  render(<ErrorAlert error={new Error("secret")} />);
  expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong.");
});
