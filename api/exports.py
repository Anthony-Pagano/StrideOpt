"""CSV and ICS renderings of a finished plan."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta, timezone

from api.schemas import PlanResultOut, SegmentOut

MAX_LINE_OCTETS = 75


def segment_text(seg: SegmentOut) -> str:
    """`<label> [<repeats> × ]<amount>[ @ <target>]`; the target "easy" is written ` easy`."""
    parts = [seg.label]
    if seg.repeats > 1:
        parts.append(f"{seg.repeats} ×")
    if seg.duration_s is not None:
        if seg.duration_s % 60 == 0:
            parts.append(f"{seg.duration_s // 60} min")
        else:
            parts.append(f"{seg.duration_s} s")
    elif seg.distance_m is not None:
        parts.append(f"{seg.distance_m} m")
    text = " ".join(parts)
    if seg.target == "easy":
        return f"{text} easy"
    if seg.target:
        return f"{text} @ {seg.target}"
    return text


def to_csv(result: PlanResultOut) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["date", "sport", "workout_name", "duration_min", "targets"])
    for d in result.days:
        writer.writerow([
            d.date.isoformat(),
            d.sport,
            d.name,
            d.duration_min,
            "; ".join(segment_text(s) for s in d.segments_absolute),
        ])
    return out.getvalue()


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def _fold(line: str) -> list[str]:
    """Split a content line into physical lines of at most 75 octets (UTF-8), never inside a
    character; continuation lines start with one space, which counts toward their 75."""
    physical: list[str] = []
    current: list[str] = []
    size = 0
    limit = MAX_LINE_OCTETS
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > limit:
            physical.append("".join(current))
            current, size, limit = [" "], 1, MAX_LINE_OCTETS
        current.append(ch)
        size += n
    physical.append("".join(current))
    return physical


def _day(d: date) -> str:
    return d.strftime("%Y%m%d")


def to_ics(job_id: str, result: PlanResultOut, stamp: datetime) -> str:
    dtstamp = stamp.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//StrideOpt//Plan//EN",
        "CALSCALE:GREGORIAN",
    ]
    for d in result.days:
        if d.sport == "rest":
            continue
        description = "\n".join(segment_text(s) for s in d.segments_absolute)
        lines += [
            "BEGIN:VEVENT",
            f"UID:{job_id}-{_day(d.date)}@strideopt",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART;VALUE=DATE:{_day(d.date)}",
            f"DTEND;VALUE=DATE:{_day(d.date + timedelta(days=1))}",
            f"SUMMARY:{_escape(d.name)}",
            f"DESCRIPTION:{_escape(description)}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "".join(f"{p}\r\n" for line in lines for p in _fold(line))
