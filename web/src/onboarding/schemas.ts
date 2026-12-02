import { z } from "zod";
import { daysBetween, isIsoDate } from "../lib/dates";
import { parseClock } from "../lib/format";
import type { InScopeSport } from "./state";

export const goalFormSchema = z.object({
  eventId: z.string().min(1, "Choose a goal race"),
  goalTime: z
    .string()
    .refine(
      (t) => parseClock(t) !== null,
      "Enter a time as h:mm:ss, e.g. 7:00:00",
    ),
});
export type GoalForm = z.infer<typeof goalFormSchema>;

const isoDate = z.string().refine(isIsoDate, "Enter a valid date");

export const datesFormSchema = z
  .object({ start: isoDate, race: isoDate })
  .check((ctx) => {
    const { start, race } = ctx.value;
    if (!isIsoDate(start) || !isIsoDate(race)) return;
    const days = daysBetween(start, race);
    if (days <= 0) {
      ctx.issues.push({
        code: "custom",
        message: "The race must be after the block start",
        path: ["race"],
        input: ctx.value,
      });
    } else if (days < 7 || days > 364) {
      ctx.issues.push({
        code: "custom",
        message: "The block must be between 1 and 52 weeks",
        path: ["race"],
        input: ctx.value,
      });
    }
  });
export type DatesForm = z.infer<typeof datesFormSchema>;

export const hoursFormSchema = z.object({
  ceiling: z
    .number("Enter the hours you can train in a week")
    .gt(0, "Enter more than 0 hours")
    .max(40, "At most 40 hours a week"),
});
export type HoursForm = z.infer<typeof hoursFormSchema>;

export const athleteFormSchema = z.object({
  gender: z.enum(["male", "female"], "Choose a gender"),
  ageGroup: z.string().min(1, "Choose an age group"),
});
export type AthleteForm = z.infer<typeof athleteFormSchema>;

const bikeSection = z.object({
  missing: z.boolean(),
  kind: z.enum(["ftp", "twenty_min"]),
  watts: z.string(),
});
const runSection = z.object({
  missing: z.boolean(),
  kind: z.enum(["5k", "10k"]),
  time: z.string(),
});
const swimSection = z.object({
  missing: z.boolean(),
  t400: z.string(),
  t200: z.string(),
});

export const SWIM_RATIO_MESSAGE =
  "Your 400 m time must be at least twice your 200 m time.";
export const NO_BENCHMARK_MESSAGE = "Enter at least one benchmark";

/** The benchmark form: one section per sport, each with a "I don't have this" toggle. */
export function benchmarksFormSchema(sports: InScopeSport[]) {
  return z
    .object({
      bike: bikeSection.optional(),
      run: runSection.optional(),
      swim: swimSection.optional(),
      // Carries the form-level "at least one benchmark" error; never has a value.
      form: z.never().optional(),
    })
    .check((ctx) => {
      const { bike, run, swim } = ctx.value;
      const fail = (path: (string | number)[], message: string) => {
        ctx.issues.push({ code: "custom", message, path, input: ctx.value });
      };
      let present = 0;
      if (sports.includes("bike") && bike && !bike.missing) {
        present += 1;
        const watts = Number(bike.watts);
        if (bike.watts.trim() === "" || !Number.isFinite(watts) || watts <= 0) {
          fail(["bike", "watts"], "Enter your power in watts");
        }
      }
      if (sports.includes("run") && run && !run.missing) {
        present += 1;
        if (parseClock(run.time) === null) {
          fail(["run", "time"], "Enter a time as mm:ss or h:mm:ss");
        }
      }
      if (sports.includes("swim") && swim && !swim.missing) {
        present += 1;
        const t400 = parseClock(swim.t400);
        const t200 = parseClock(swim.t200);
        if (t400 === null) fail(["swim", "t400"], "Enter a time as mm:ss");
        if (t200 === null) fail(["swim", "t200"], "Enter a time as mm:ss");
        if (t400 !== null && t200 !== null && t400 < 2 * t200) {
          fail(["swim", "t400"], SWIM_RATIO_MESSAGE);
        }
      }
      if (present === 0) fail(["form"], NO_BENCHMARK_MESSAGE);
    });
}
export type BenchmarksForm = z.infer<ReturnType<typeof benchmarksFormSchema>>;

const HOURS_MESSAGE = "Enter 0 or more hours";

/** Recent weekly hours: one number per sport in the event, each at least 0. */
export function recentFormSchema(sports: InScopeSport[]) {
  const hours = z.number(HOURS_MESSAGE).min(0, HOURS_MESSAGE);
  const pick = (sport: InScopeSport) =>
    sports.includes(sport) ? hours : hours.optional();
  return z.object({
    swim: pick("swim"),
    bike: pick("bike"),
    run: pick("run"),
  });
}
export type RecentForm = z.infer<ReturnType<typeof recentFormSchema>>;
