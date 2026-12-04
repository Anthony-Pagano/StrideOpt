import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import { classifyRunError } from "./runErrors";

describe("classifyRunError", () => {
  it.each([
    ["a validation 422", new ApiError("goal_time_seconds: too fast", 422), { kind: "form" }],
    [
      "the block-length cap",
      new ApiError("blocks longer than 24 weeks are not available on this deployment", 422),
      { kind: "step", step: "dates" },
    ],
    [
      "the weekly-hours cap",
      new ApiError("weekly hours above 20 are not available on this deployment", 422),
      { kind: "step", step: "hours" },
    ],
    [
      "a block-length cap by its field, whatever its wording",
      new ApiError("this deployment plans at most 12 weeks", 422, "block_weeks"),
      { kind: "step", step: "dates" },
    ],
    [
      "a weekly-hours cap by its field, whatever its wording",
      new ApiError("this deployment plans at most 10 hours a week", 422, "weekly_hours"),
      { kind: "step", step: "hours" },
    ],
    [
      "the field over the sentence",
      new ApiError(
        "weekly hours above 20 are not available on this deployment",
        422,
        "block_weeks",
      ),
      { kind: "step", step: "dates" },
    ],
    [
      "a cap at any value",
      new ApiError("weekly hours above 12.5 are not available on this deployment", 422),
      { kind: "step", step: "hours" },
    ],
    [
      "no feasible schedule",
      new ApiError("no feasible schedule: nothing fits", 422),
      { kind: "infeasible" },
    ],
    ["busy", new ApiError("the planner is busy; try again in a minute", 503), { kind: "failed" }],
    [
      "rate limited",
      new ApiError("Too many plans have been requested from your connection recently.", 429),
      { kind: "failed" },
    ],
    ["a timeout", new ApiError("planning took longer than 240 s", 504), { kind: "timeout" }],
    [
      "Vercel's own timeout (not JSON)",
      new ApiError("Unexpected response from the server (HTTP 504).", 504),
      { kind: "timeout" },
    ],
    [
      "a server error",
      new ApiError("The server had a problem. Please try again.", 500),
      { kind: "failed" },
    ],
    ["a network error", new ApiError("Couldn't reach the planner.", null), { kind: "failed" }],
    ["anything else", new Error("boom"), { kind: "failed" }],
  ])("%s", (_name, error, expected) => {
    expect(classifyRunError(error)).toEqual(expected);
  });
});
