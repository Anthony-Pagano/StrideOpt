import { z } from "zod";
import { daysBetween, isIsoDate } from "../lib/dates";
import { parseClock } from "../lib/format";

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
