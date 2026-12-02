const HMS_RE = /^(\d+):(\d{2}):(\d{2})$/;
const MS_RE = /^(\d+):(\d{2})$/;

/** Parse h:mm:ss, mm:ss or m:ss into seconds; null if invalid or zero. */
export function parseClock(text: string): number | null {
  const t = text.trim();
  let hours = 0;
  let minutes: number;
  let seconds: number;
  const hms = HMS_RE.exec(t);
  const ms = hms ? null : MS_RE.exec(t);
  if (hms) {
    hours = Number(hms[1]);
    minutes = Number(hms[2]);
    seconds = Number(hms[3]);
    if (minutes >= 60) return null;
  } else if (ms) {
    minutes = Number(ms[1]);
    seconds = Number(ms[2]);
  } else {
    return null;
  }
  if (seconds >= 60) return null;
  const total = hours * 3600 + minutes * 60 + seconds;
  return total > 0 ? total : null;
}

function pad(n: number): string {
  return String(n).padStart(2, "0");
}

/** h:mm:ss, rounded to the second. */
export function formatClock(seconds: number): string {
  const s = Math.round(seconds);
  return `${String(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}:${pad(s % 60)}`;
}

/** h:mm, rounded to the nearest minute. */
export function formatHeaderTime(seconds: number): string {
  const m = Math.round(seconds / 60);
  return `${String(Math.floor(m / 60))}:${pad(m % 60)}`;
}

export function formatMinutes(min: number): string {
  const h = Math.floor(min / 60);
  const m = Math.round(min - h * 60);
  if (h === 0) return `${String(m)} min`;
  if (m === 0) return `${String(h)} h`;
  return `${String(h)} h ${String(m)} min`;
}

/** m:ss below an hour, h:mm:ss from an hour. */
export function formatSegmentDuration(seconds: number): string {
  const s = Math.round(seconds);
  if (s >= 3600) return formatClock(s);
  return `${String(Math.floor(s / 60))}:${pad(s % 60)}`;
}

/** Hours with one decimal, dropping ".0". */
export function formatHours(minutes: number): string {
  return (Math.round((minutes / 60) * 10) / 10).toString();
}
