"""Anchors: bike FTP, run threshold speed, swim CSS, from benchmarks."""

from __future__ import annotations

from dataclasses import dataclass

from optimiser.config.loader import Config
from optimiser.events.types import Sport
from optimiser.profile.schema import Benchmarks

_CSS_SHORT_M = 200.0  # definition of the CSS formula
_FIVE_K_M = 5000.0
_TEN_K_M = 10000.0


@dataclass(frozen=True)
class Anchors:
    ftp_watts: float | None
    run_threshold_speed_mps: float | None
    css_speed_mps: float | None

    def for_sport(self, sport: Sport) -> float | None:
        if sport == "bike":
            return self.ftp_watts
        if sport == "run":
            return self.run_threshold_speed_mps
        return self.css_speed_mps


def compute_anchors(benchmarks: Benchmarks, config: Config) -> Anchors:
    ftp = run = css = None
    b = benchmarks.bike
    if b is not None:
        if b.ftp_watts is not None:
            ftp = b.ftp_watts
        else:
            ftp = b.twenty_min_power_watts * config.value("bike_ftp_from_20min_factor")
    r = benchmarks.run
    if r is not None:
        if r.ten_k_seconds is not None:
            run = _TEN_K_M / r.ten_k_seconds * config.value("run_threshold_speed_from_10k_factor")
        else:
            run = _FIVE_K_M / r.five_k_seconds * config.value("run_threshold_speed_from_5k_factor")
    s = benchmarks.swim
    if s is not None:
        css = _CSS_SHORT_M / (s.css_400_seconds - s.css_200_seconds)
    return Anchors(ftp, run, css)
