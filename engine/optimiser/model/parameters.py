"""PhysioModelV1's parameter checks, callable before a model is built (prepare_inputs runs them first,
because the baseline's steady-state fitness already uses fitness_tau_days, transfer and recent_training).

Imported by PhysioModelV1 and by prepare_inputs, so it must not import either of them.
"""
from __future__ import annotations

import math
from typing import Any

from optimiser.config.loader import Config, ConfigError


def components_in_scope(sports: tuple[str, ...]) -> tuple[str, ...]:
    """The fatigue components the model tracks for these sports: upper body only when swimming is in scope."""
    return ("overall", "legs") + (("upper",) if "swim" in sports else ())


def validate_parameters(sports: tuple[str, ...], config: Config) -> None:
    """Refuse parameter values under which the model could not meet the search's contract (P2, P3).

    Only the sports and components in scope are checked. Runs before any value is used, so a bad
    value is a ConfigError and never a ZeroDivisionError or a math domain error.
    """
    comps = components_in_scope(sports)

    def number(name: str, value: Any, what: str) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ConfigError(f"{name}: {what} must be a finite number, got {value!r}")
        return float(value)

    def check(name: str, value: Any, what: str, ok: Any, rule: str) -> None:
        if not ok(number(name, value, what)):
            raise ConfigError(f"{name}: {what} must be {rule}, got {value!r}")

    positive, non_negative = (lambda v: v > 0.0), (lambda v: v >= 0.0)
    for name, keys in (("fitness_tau_days", sports), ("fatigue_tau_days", comps),
                       ("fatigue_cap", comps), ("eps_fitness_minutes", sports),
                       ("acwr_floor", comps), ("chronic_stimulus_per_hour", sports)):
        table = config.value(name)
        for k in keys:
            check(name, table[k], f"[{k}]", positive, "greater than 0")
    for name, keys in (("fitness_tau_days", sports), ("fatigue_tau_days", comps)):
        table = config.value(name)
        for k in keys:                      # the daily decay exp(-1/tau) must stay below 1 in floating point
            check(name, table[k], f"[{k}]", lambda v: math.exp(-1.0 / v) < 1.0,
                  "small enough that its daily decay is below 1")
    transfer = config.value("transfer")
    for t in sports:
        for s in sports:
            check("transfer", transfer[t][s], f"[{t}][{s}]", non_negative, "at least 0")
    check("fatigue_fitness_relief", config.value("fatigue_fitness_relief"), "value", non_negative, "at least 0")
    tolerance = config.value("session_tolerance")
    for field in ("base", "per_fitness_z"):
        for s in sports:
            check("session_tolerance", tolerance[field][s], f"{field}[{s}]", non_negative, "at least 0")
    cost = config.value("fatigue_cost")
    for c in comps:
        check("fatigue_cost", cost["weight"][c], f"weight[{c}]", non_negative, "at least 0")
    check("fatigue_cost", cost["exponent"], "exponent", positive, "greater than 0")
    penalty = config.value("race_fatigue_penalty_z")
    for s in sports:
        for c in comps:
            check("race_fatigue_penalty_z", penalty[s][c], f"[{s}][{c}]", non_negative, "at least 0")
    recent = config.value("recent_training")
    check("recent_training", recent["stimulus_per_hour"], "stimulus_per_hour", non_negative, "at least 0")
    for field in ("leg_factor", "upper_factor"):
        for s in sports:
            check("recent_training", recent[field][s], f"{field}[{s}]", non_negative, "at least 0")
    check("acwr_max", config.value("acwr_max"), "value", positive, "greater than 0")
    check("acwr_soft", config.value("acwr_soft"), "value", non_negative, "at least 0")
    check("acwr_cost_weight", config.value("acwr_cost_weight"), "value", non_negative, "at least 0")
    boxes = config.value("eps_fatigue_boxes")
    for c in comps:
        check("eps_fatigue_boxes", boxes[c], f"[{c}]", lambda v: v >= 1.0 and v == int(v),
              "a whole number, at least 1")
    box_range = config.value("fitness_box_range_pct")
    check("fitness_box_range_pct", box_range["slower"], "slower", non_negative, "at least 0")
    check("fitness_box_range_pct", box_range["faster"], "faster", lambda v: 0.0 <= v < 100.0,
          "at least 0 and below 100")
