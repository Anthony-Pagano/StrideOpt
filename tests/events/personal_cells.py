"""Every identifying cell of the two synthetic source fixtures, for the privacy tests.

Not a test module. IDENTIFIERS is derived from the fixtures, so a row added to
either fixture is covered without editing any test. CONTACT is the address the
tests put in the User-Agent; it must not reach any output either.
"""

from __future__ import annotations

import csv
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
CONTACT = "ops@example.org"

# The columns the adapters drop because they identify a person: names, home towns,
# countries, bibs and ranks (see the docstrings of zenodo_marathons and zenodo_ironman).
IDENTIFYING_COLUMNS: dict[str, tuple[str, ...]] = {
    "zenodo_marathons_sample.csv": ("Name", "Country", "data"),
    "zenodo_ironman_sample.csv": (
        "bib", "country", "country_iso2", "rank_overall", "rank_gender", "rank_group",
        "swim_rank", "bike_rank", "run_rank"),
}


def _too_short(cell: str) -> bool:
    """Short numbers and strings would match times and counts by accident."""
    return (cell.isdigit() and len(cell) < 5) or len(cell) < 4


def _identifiers() -> list[str]:
    found: set[str] = set()
    for name, columns in IDENTIFYING_COLUMNS.items():
        with (FIXTURES / name).open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            missing = set(columns) - set(reader.fieldnames or ())
            assert not missing, f"{name} has no column {sorted(missing)}"
            for record in reader:
                for column in columns:
                    # "Fakeburg," -> "Fakeburg": a leak without the comma still matches
                    cell = (record.get(column) or "").strip(" \t,;")
                    if cell and not _too_short(cell):
                        found.add(cell)
    return sorted(found)


IDENTIFIERS: list[str] = _identifiers()
