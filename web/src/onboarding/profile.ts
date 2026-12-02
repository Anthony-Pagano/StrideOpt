import type { Profile } from "../api/types";
import type { WizardData } from "./state";

/** Maps the completed wizard to the API request body. */
export function buildProfile(data: Required<WizardData>): Profile {
  const { goal, dates, hours, athlete, benchmarks, recent } = data;
  const { bike, run, swim } = benchmarks;
  return {
    goal_event_id: goal.eventId,
    goal_time_seconds: goal.goalSeconds,
    block_start_date: dates.start,
    race_date: dates.race,
    weekly_hours_ceiling: hours.ceiling,
    gender: athlete.gender,
    age_group: athlete.ageGroup,
    benchmarks: {
      bike: bike
        ? {
            ftp_watts: bike.kind === "ftp" ? bike.watts : null,
            twenty_min_power_watts:
              bike.kind === "twenty_min" ? bike.watts : null,
          }
        : null,
      run: run
        ? {
            five_k_seconds: run.kind === "5k" ? run.seconds : null,
            ten_k_seconds: run.kind === "10k" ? run.seconds : null,
          }
        : null,
      swim: swim
        ? { css_400_seconds: swim.t400, css_200_seconds: swim.t200 }
        : null,
    },
    recent_weekly_hours: {
      swim: recent.swim ?? 0,
      bike: recent.bike ?? 0,
      run: recent.run ?? 0,
    },
  };
}
