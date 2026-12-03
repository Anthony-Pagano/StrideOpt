// Writes the mock API's sample plans, each qualified and not qualified, to src/mocks/:
// the 70.3 triathlon plan (sample_plan.json, sample_plan_not_qualified.json) and a
// running-only plan per running distance (sample_plan_run_<event type>.json and
// sample_plan_run_<event type>_not_qualified.json). Run with plain `node` (Node 22+
// strips types), so keep to erasable syntax. Deterministic: fixed weekly patterns, no
// randomness and no clock. The contract test checks the output against openapi.json.
import { writeFile } from "node:fs/promises";

const BLOCK_START = "2027-01-04"; // a Monday
const BLOCK_DAYS = 111; // race day 2027-04-25 is the day after the last day
const CEILING_MINUTES = 600;
const TRIATHLON_GOAL_SECONDS = 25200;

// --- UTC calendar dates --------------------------------------------------------

function addDays(date: string, n: number): string {
  const [y, m, d] = date.split("-").map(Number);
  const t = Date.UTC(y ?? 0, (m ?? 1) - 1, d ?? 1) + n * 86_400_000;
  return new Date(t).toISOString().slice(0, 10);
}

// --- Segments, shaped like the real API's rows ----------------------------------

function row(
  label: string,
  durationS: number | null,
  distanceM: number | null,
  target: string,
  repeats = 1,
) {
  return { label, duration_s: durationS, distance_m: distanceM, target, repeats };
}

function recovery(durationS: number, repeats: number) {
  return row("Recovery", durationS, null, "easy", repeats);
}

type Row = ReturnType<typeof row>;

interface Session {
  sport: "swim" | "bike" | "run" | "brick";
  workoutId: string;
  name: string;
  seconds: number;
  rows: Row[];
}

const SWIM_PACE_S_PER_100M = { easy: 125, endurance: 110, css: 105 };

function clamp(n: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, n));
}

function roundTo(n: number, step: number): number {
  return Math.round(n / step) * step;
}

function thresholdRun(scale: number): Session {
  const reps = clamp(Math.round(5 * scale), 3, 6);
  return {
    sport: "run",
    workoutId: "run_threshold_intervals",
    name: "Threshold intervals",
    seconds: 900 + reps * (360 + 120) + 600,
    rows: [
      row("Warm-up", 900, null, "5:40/km"),
      row("Threshold intervals", 360, null, "4:10/km", reps),
      recovery(120, reps),
      row("Cool-down", 600, null, "5:40/km"),
    ],
  };
}

function enduranceSwim(scale: number): Session {
  const reps = clamp(Math.round(5 * scale), 3, 6);
  const repS = 4 * SWIM_PACE_S_PER_100M.endurance;
  return {
    sport: "swim",
    workoutId: "swim_endurance_400s",
    name: "Endurance swim",
    seconds: 600 + reps * (repS + 30) + 300,
    rows: [
      row("Warm-up", 600, null, "2:05/100m"),
      row("Endurance swim", null, 400, "1:50/100m", reps),
      recovery(30, reps),
      row("Cool-down", 300, null, "2:05/100m"),
    ],
  };
}

function cssSwim(scale: number): Session {
  const reps = clamp(Math.round(12 * scale), 8, 16);
  return {
    sport: "swim",
    workoutId: "swim_css_100s",
    name: "CSS intervals",
    seconds: 600 + reps * (SWIM_PACE_S_PER_100M.css + 15) + 300,
    rows: [
      row("Warm-up", 600, null, "2:05/100m"),
      row("CSS intervals", null, 100, "1:45/100m", reps),
      recovery(15, reps),
      row("Cool-down", 300, null, "2:05/100m"),
    ],
  };
}

function sweetSpotBike(scale: number): Session {
  const reps = clamp(Math.round(4 * scale), 2, 5);
  return {
    sport: "bike",
    workoutId: "bike_sweet_spot",
    name: "Sweet spot intervals",
    seconds: 900 + reps * (600 + 300) + 600,
    rows: [
      row("Warm-up", 900, null, "150 W"),
      row("Sweet spot intervals", 600, null, "250 W", reps),
      recovery(300, reps),
      row("Cool-down", 600, null, "150 W"),
    ],
  };
}

function enduranceRide(scale: number): Session {
  const seconds = roundTo(180 * scale, 15) * 60;
  return {
    sport: "bike",
    workoutId: "bike_endurance",
    name: "Endurance ride",
    seconds,
    rows: [row("Endurance ride", seconds, null, "190 W")],
  };
}

function longRun(scale: number): Session {
  const seconds = roundTo(100 * scale, 5) * 60;
  return {
    sport: "run",
    workoutId: "run_long",
    name: "Long run",
    seconds,
    rows: [row("Long run", seconds, null, "5:20/km")],
  };
}

function brick(scale: number): Session {
  const bikeS = roundTo(120 * scale, 15) * 60;
  const runS = roundTo(30 * scale, 5) * 60;
  return {
    sport: "brick",
    workoutId: "brick_bike_run",
    name: "Bike-run brick",
    seconds: bikeS + runS,
    rows: [row("Bike", bikeS, null, "200 W"), row("Run", runS, null, "4:50/km")],
  };
}

function raceWeekOpeners(sport: "run" | "bike" | "swim"): Session {
  if (sport === "run") {
    return {
      sport,
      workoutId: "run_openers",
      name: "Race-pace openers",
      seconds: 600 + 3 * (180 + 120) + 600,
      rows: [
        row("Warm-up", 600, null, "5:40/km"),
        row("Race-pace openers", 180, null, "4:30/km", 3),
        recovery(120, 3),
        row("Cool-down", 600, null, "5:40/km"),
      ],
    };
  }
  if (sport === "bike") {
    return {
      sport,
      workoutId: "bike_openers",
      name: "Bike openers",
      seconds: 600 + 3 * (120 + 180) + 600,
      rows: [
        row("Warm-up", 600, null, "150 W"),
        row("Bike openers", 120, null, "260 W", 3),
        recovery(180, 3),
        row("Cool-down", 600, null, "150 W"),
      ],
    };
  }
  return {
    sport,
    workoutId: "swim_easy",
    name: "Easy swim",
    seconds: 1200,
    rows: [row("Easy swim", 1200, null, "2:05/100m")],
  };
}

// --- The 70.3 block --------------------------------------------------------------

// Per week: volume scale, whether it is a recovery or taper week (no Friday swim),
// and whether Saturday is a brick. Builds to a peak in weeks 10-11, with recovery
// weeks 4, 8 and 12 and a taper in weeks 14-15. Week 16 is the 6-day race week.
const WEEKS = [
  { scale: 0.7, light: false, brick: false },
  { scale: 0.76, light: false, brick: false },
  { scale: 0.82, light: false, brick: false },
  { scale: 0.62, light: true, brick: false },
  { scale: 0.84, light: false, brick: false },
  { scale: 0.9, light: false, brick: true },
  { scale: 0.96, light: false, brick: false },
  { scale: 0.66, light: true, brick: false },
  { scale: 0.98, light: false, brick: true },
  { scale: 1.0, light: false, brick: false },
  { scale: 1.0, light: false, brick: true },
  { scale: 0.7, light: true, brick: false },
  { scale: 0.94, light: false, brick: true },
  { scale: 0.78, light: false, brick: false },
  { scale: 0.55, light: true, brick: false },
];

// Monday-first slots of a training week; null is a rest day.
function trainingWeek(w: (typeof WEEKS)[number]): (Session | null)[] {
  return [
    null,
    thresholdRun(w.scale),
    enduranceSwim(w.scale),
    sweetSpotBike(w.scale),
    w.light ? null : cssSwim(w.scale),
    w.brick ? brick(w.scale) : enduranceRide(w.scale),
    longRun(w.scale),
  ];
}

const RACE_WEEK: (Session | null)[] = [
  null,
  raceWeekOpeners("run"),
  raceWeekOpeners("swim"),
  raceWeekOpeners("bike"),
  null,
  null, // the day before the race
];

const triathlonSlots: (Session | null)[] = [...WEEKS.flatMap(trainingWeek), ...RACE_WEEK];

// --- Running-only blocks ------------------------------------------------------------

// One runner for every distance (paces from a 50-minute 10 km), with each distance's
// volume and long run: a 10 km plan peaks at an 80-minute long run (about 13 km),
// a marathon plan at 3 hours (about 29 km).
const RUN_PACE = { easy: "6:00/km", long: "6:10/km", threshold: "4:50/km" };

interface RunDistance {
  eventType: "10k" | "half_marathon" | "marathon";
  racePaceWorkout: string;
  goalSeconds: number;
  racePace: string;
  // Minutes at a week scale of 1.0 (the peak weeks).
  midweekEasyMin: number;
  weekendEasyMin: number;
  racePaceMin: number;
  longRunMin: number;
  // The starting estimate's margin over the prediction, and the fatigue costs.
  baselineGainSeconds: number;
  fatigueCost: { qualified: number; notQualified: number };
}

const RUN_DISTANCES: RunDistance[] = [
  {
    eventType: "10k",
    racePaceWorkout: "10 km-pace run",
    goalSeconds: 3000, // 50:00
    racePace: "5:00/km",
    midweekEasyMin: 40,
    weekendEasyMin: 35,
    racePaceMin: 20,
    longRunMin: 80,
    baselineGainSeconds: 180,
    fatigueCost: { qualified: 182.5, notQualified: 201.75 },
  },
  {
    eventType: "half_marathon",
    racePaceWorkout: "Half-marathon-pace run",
    goalSeconds: 6600, // 1:50:00
    racePace: "5:13/km",
    midweekEasyMin: 50,
    weekendEasyMin: 45,
    racePaceMin: 30,
    longRunMin: 115,
    baselineGainSeconds: 420,
    fatigueCost: { qualified: 238.25, notQualified: 263.5 },
  },
  {
    eventType: "marathon",
    racePaceWorkout: "Marathon-pace run",
    goalSeconds: 14400, // 4:00:00
    racePace: "5:41/km",
    midweekEasyMin: 60,
    weekendEasyMin: 50,
    racePaceMin: 45,
    longRunMin: 180,
    baselineGainSeconds: 900,
    fatigueCost: { qualified: 304.5, notQualified: 336.0 },
  },
];

function runIntervals(scale: number): Session {
  const reps = clamp(Math.round(5 * scale), 3, 6);
  return {
    sport: "run",
    workoutId: "run_threshold_intervals",
    name: "Threshold intervals",
    seconds: 900 + reps * (360 + 120) + 600,
    rows: [
      row("Warm-up", 900, null, RUN_PACE.easy),
      row("Threshold intervals", 360, null, RUN_PACE.threshold, reps),
      recovery(120, reps),
      row("Cool-down", 600, null, RUN_PACE.easy),
    ],
  };
}

function easyRun(minutes: number): Session {
  const seconds = roundTo(minutes, 5) * 60;
  return {
    sport: "run",
    workoutId: "run_easy",
    name: "Easy run",
    seconds,
    rows: [row("Easy run", seconds, null, RUN_PACE.easy)],
  };
}

function racePaceRun(d: RunDistance, scale: number): Session {
  const blockS = roundTo(d.racePaceMin * scale, 5) * 60;
  return {
    sport: "run",
    workoutId: "run_race_pace",
    name: d.racePaceWorkout,
    seconds: 900 + blockS + 600,
    rows: [
      row("Warm-up", 900, null, RUN_PACE.easy),
      row("Race pace", blockS, null, d.racePace),
      row("Cool-down", 600, null, RUN_PACE.easy),
    ],
  };
}

function longRunFor(d: RunDistance, scale: number): Session {
  const seconds = roundTo(d.longRunMin * scale, 5) * 60;
  return {
    sport: "run",
    workoutId: "run_long",
    name: "Long run",
    seconds,
    rows: [row("Long run", seconds, null, RUN_PACE.long)],
  };
}

// Monday-first: rest, intervals, easy, race pace (not in recovery or taper weeks), rest,
// easy, long.
function runningWeek(d: RunDistance, w: (typeof WEEKS)[number]): (Session | null)[] {
  return [
    null,
    runIntervals(w.scale),
    easyRun(d.midweekEasyMin * w.scale),
    w.light ? null : racePaceRun(d, w.scale),
    null,
    easyRun(d.weekendEasyMin * w.scale),
    longRunFor(d, w.scale),
  ];
}

function runOpeners(d: RunDistance): Session {
  return {
    sport: "run",
    workoutId: "run_openers",
    name: "Race-pace openers",
    seconds: 600 + 3 * (180 + 120) + 600,
    rows: [
      row("Warm-up", 600, null, RUN_PACE.easy),
      row("Race-pace openers", 180, null, d.racePace, 3),
      recovery(120, 3),
      row("Cool-down", 600, null, RUN_PACE.easy),
    ],
  };
}

function runningRaceWeek(d: RunDistance): (Session | null)[] {
  return [
    null,
    runOpeners(d),
    easyRun(30),
    null,
    easyRun(20),
    null, // the day before the race
  ];
}

function runningSlots(d: RunDistance): (Session | null)[] {
  return [...WEEKS.flatMap((w) => runningWeek(d, w)), ...runningRaceWeek(d)];
}

// --- From sessions to a plan ----------------------------------------------------------

function toDays(slots: (Session | null)[]) {
  if (slots.length !== BLOCK_DAYS) {
    throw new Error(`expected ${String(BLOCK_DAYS)} days, got ${String(slots.length)}`);
  }
  return slots.map((s, i) => {
    const date = addDays(BLOCK_START, i);
    if (s === null) {
      const rest: Row[] = [];
      return {
        date,
        sport: "rest",
        workout_id: null,
        name: "Rest",
        duration_min: 0,
        segments_absolute: rest,
      };
    }
    return {
      date,
      sport: s.sport,
      workout_id: s.workoutId,
      name: s.name,
      duration_min: Math.round(s.seconds / 60),
      segments_absolute: s.rows,
    };
  });
}

type PlanDay = ReturnType<typeof toDays>[number];

function weeklySummary(days: PlanDay[]) {
  const weeks: { week_start: string; minutes_used: number; ceiling_minutes: number }[] = [];
  days.forEach((d, i) => {
    if (i % 7 === 0) {
      weeks.push({ week_start: d.date, minutes_used: 0, ceiling_minutes: CEILING_MINUTES });
    }
    const week = weeks[weeks.length - 1];
    if (week) week.minutes_used += d.duration_min;
  });
  for (const w of weeks) {
    if (w.minutes_used > CEILING_MINUTES) {
      throw new Error(`week ${w.week_start} is over the ceiling`);
    }
  }
  return weeks;
}

// Splits for a 70.3 that sum to `predicted`; the run absorbs the remainder.
function triathlonSplits(predicted: number): Record<string, number> {
  const swim = 2400;
  const t1 = 240;
  const bike = 13_200;
  const t2 = 180;
  return { swim, t1, bike, t2, run: predicted - swim - t1 - bike - t2 };
}

const model_provenance = [
  {
    parameter: "bike_ftp_from_20min_factor",
    value: 0.95,
    status: "assumption",
    source: "mock: common field-test convention",
  },
  {
    parameter: "run_race_fraction_of_threshold_speed",
    value: { ironman_70_3: 0.88, marathon: 0.9 },
    status: "assumption",
    source: "mock: placeholder, not validated",
  },
  {
    parameter: "events_min_n",
    value: 200,
    status: "decision",
    source: "mock: fixed for the sample plan",
  },
  {
    parameter: "catalogue",
    value: "mock-v1",
    status: "evidence",
    source: "mock: sample workout catalogue",
  },
];

// The field the real API's fixture gives a plan for the generic 70.3: made-up results, said so.
const field = {
  source: "synthetic fixture — not real data",
  synthetic: true,
  pooled: true,
  races: 1,
  years: "2025",
};

const search_meta = {
  mode: "mock",
  eps: null,
  eps_scale: null,
  retries: 0,
  layers: BLOCK_DAYS,
  max_labels: 0,
  runtime_s: 0,
};

interface PlanSpec {
  slots: (Session | null)[];
  goalSeconds: number;
  baselineGainSeconds: number;
  // The real API's predicted_splits: the event's segments, so only "run" for a running race.
  splits: (predicted: number) => Record<string, number>;
  fatigueCost: { qualified: number; notQualified: number };
}

function plan(spec: PlanSpec, qualified: boolean) {
  const days = toDays(spec.slots);
  const predicted = qualified ? spec.goalSeconds - 120 : spec.goalSeconds + 180;
  return {
    qualified,
    goal_seconds: spec.goalSeconds,
    predicted_finish_seconds: predicted,
    miss_seconds: qualified ? null : predicted - spec.goalSeconds,
    baseline_finish_seconds: predicted + spec.baselineGainSeconds,
    predicted_splits: spec.splits(predicted),
    total_fatigue_cost: qualified ? spec.fatigueCost.qualified : spec.fatigueCost.notQualified,
    days,
    weekly_summary: weeklySummary(days),
    model_provenance,
    search_meta,
    field,
  };
}

async function write(name: string, body: unknown): Promise<void> {
  const out = new URL(`../src/mocks/${name}`, import.meta.url);
  await writeFile(out, JSON.stringify(body, null, 2) + "\n");
  console.log(`Wrote ${out.pathname}`);
}

function logWeeks(days: PlanDay[]): void {
  for (const w of weeklySummary(days)) {
    const week = days.filter((d) => d.date >= w.week_start && d.date < addDays(w.week_start, 7));
    const sessions = week.filter((d) => d.sport !== "rest").length;
    const longest = Math.max(...week.map((d) => d.duration_min));
    console.log(
      `${w.week_start}  ${String(sessions)} sessions  ${String(w.minutes_used)} min  ` +
        `longest ${String(longest)} min`,
    );
  }
}

const triathlon: PlanSpec = {
  slots: triathlonSlots,
  goalSeconds: TRIATHLON_GOAL_SECONDS,
  baselineGainSeconds: 1500,
  splits: triathlonSplits,
  fatigueCost: { qualified: 412.5, notQualified: 455.25 },
};
await write("sample_plan.json", plan(triathlon, true));
await write("sample_plan_not_qualified.json", plan(triathlon, false));
logWeeks(toDays(triathlon.slots));

for (const d of RUN_DISTANCES) {
  const running: PlanSpec = {
    slots: runningSlots(d),
    goalSeconds: d.goalSeconds,
    baselineGainSeconds: d.baselineGainSeconds,
    splits: (predicted) => ({ run: predicted }),
    fatigueCost: d.fatigueCost,
  };
  await write(`sample_plan_run_${d.eventType}.json`, plan(running, true));
  await write(`sample_plan_run_${d.eventType}_not_qualified.json`, plan(running, false));
  logWeeks(toDays(running.slots));
}
