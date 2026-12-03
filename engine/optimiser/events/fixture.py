"""Deterministic synthetic race-results fixture (spec §5.1), run through the real ingest."""

from __future__ import annotations

import csv
import json
import math
import tempfile
from importlib import resources
from pathlib import Path
from statistics import NormalDist

from sqlalchemy.orm import Session

from optimiser.config.loader import Config
from optimiser.events.db import SYNTHETIC_SOURCE, open_db, sync_generic_events, upsert_event
from optimiser.events.ingest import NORMALISED_COLUMNS, IngestReport, ingest_results
from optimiser.events.types import AGE_GROUPS, GENDERS

_TRI_SEGMENTS = ("swim", "t1", "bike", "t2", "run")


def load_fixture_params(path: Path | None = None) -> dict:
    if path is None:
        text = (resources.files("optimiser.events") / "fixtures" / "synthetic_v1.json").read_text(
            encoding="utf-8")
    else:
        text = Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def write_synthetic_csv(path: Path, params: dict) -> None:
    n = params["finishers_per_stratum"]
    inv_cdf = NormalDist().inv_cdf
    year = params["year"]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(NORMALISED_COLUMNS)
        for event in params["events"]:
            segments = event["segments"]
            for name, seg in segments.items():
                if math.gcd(seg["rank_multiplier"], n) != 1:
                    raise ValueError(
                        f"{event['id']} {name}: rank_multiplier {seg['rank_multiplier']} "
                        f"is not coprime with finishers_per_stratum {n}")
            for gender in GENDERS:
                for age in AGE_GROUPS:
                    factor = params["gender_factor"][gender] * params["age_factor"][age]
                    for i in range(n):
                        times = {}
                        for name, seg in segments.items():
                            rank = (i * seg["rank_multiplier"]) % n
                            u = (rank + 0.5) / n
                            times[name] = round(
                                seg["median_s"] * factor * math.exp(seg["sigma"] * inv_cdf(u)))
                        if "total" not in times:
                            times["total"] = sum(times[s] for s in _TRI_SEGMENTS)
                        cells = [times.get(c[:-2], "") for c in NORMALISED_COLUMNS[4:10]]
                        writer.writerow([event["id"], year, gender, age, *cells, "finisher"])
                    for status, count in (("dnf", params["dnf_per_stratum"]),
                                          ("dsq", params["dsq_per_stratum"])):
                        for _ in range(count):
                            writer.writerow([event["id"], year, gender, age,
                                             "", "", "", "", "", "", status])


def build_fixture_db(db_path: str | Path, config: Config) -> IngestReport:
    params = load_fixture_params()
    engine = open_db(db_path)
    with Session(engine) as session, tempfile.TemporaryDirectory() as tmp:
        for e in params["events"]:
            upsert_event(session, id=e["id"], name=e["name"], event_type=e["event_type"],
                         location=e["location"], course_notes=e["course_notes"])
        csv_path = Path(tmp) / "synthetic_results.csv"
        write_synthetic_csv(csv_path, params)
        report = ingest_results(
            session, [csv_path], source=SYNTHETIC_SOURCE,
            bounds=config.value("ingest_segment_bounds_s"))
        sync_generic_events(session)
        session.commit()
    engine.dispose()
    return report
