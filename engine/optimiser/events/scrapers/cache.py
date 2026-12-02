"""Anonymised row cache: normalised rows on disk, one CSV per race and year.

Layout: <root>/<source_id>/manifest.json and
<root>/<source_id>/rows/<race_id>/<year>.csv. Writers stage in
<root>/<source_id>.partial/ and swap it in on commit, so readers never see a
half-written cache. Only normalised columns are stored (see ResultRow).
"""

from __future__ import annotations

import csv
import dataclasses
import json
import shutil
from collections.abc import Iterator
from pathlib import Path

from optimiser.events.ingest import NORMALISED_COLUMNS
from optimiser.events.scrapers.base import RaceRef, ResultRow

MAX_ROWS_PER_FILE = 2_000
MAX_BUFFERED_ROWS = 50_000  # across all files; reaching it flushes every buffer
_MANIFEST = "manifest.json"


class RowCacheWriter:
    def __init__(self, root: Path, source_id: str) -> None:
        self._root = Path(root)
        self._final = self._root / source_id
        self._stage = self._root / f"{source_id}.partial"
        self._old = self._root / f"{source_id}.old"
        shutil.rmtree(self._stage, ignore_errors=True)
        self._stage.mkdir(parents=True)
        self._buffers: dict[tuple[str, int], list[list[str]]] = {}
        self._races: dict[tuple[str, int], dict] = {}
        self.buffered_rows = 0

    def _path(self, race_id: str, year: int) -> Path:
        return self._stage / "rows" / race_id / f"{year}.csv"

    def add(self, race: RaceRef, row: ResultRow) -> None:
        # replace() re-validates event_id as a slug, which also keeps paths safe.
        row = dataclasses.replace(row, event_id=race.race_id)
        key = (race.race_id, race.year)
        if key not in self._races:
            self._races[key] = {
                "race_id": race.race_id, "name": race.name, "event_type": race.event_type,
                "year": race.year, "url": race.url, "rows": 0}
        self._races[key]["rows"] += 1
        buf = self._buffers.setdefault(key, [])
        buf.append(row.cells())
        self.buffered_rows += 1
        if len(buf) >= MAX_ROWS_PER_FILE:
            self._flush(key)
        if self.buffered_rows >= MAX_BUFFERED_ROWS:
            self._flush_all()

    def _flush_all(self) -> None:
        for key in list(self._buffers):
            self._flush(key)
        self._buffers.clear()

    def _flush(self, key: tuple[str, int]) -> None:
        buf = self._buffers.get(key)
        if not buf:
            return
        self.buffered_rows -= len(buf)
        path = self._path(*key)
        new = not path.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(NORMALISED_COLUMNS)
            w.writerows(buf)
        buf.clear()

    def commit(self, manifest: dict) -> dict:
        self._flush_all()
        written = {**manifest, "races": [self._races[k] for k in sorted(self._races)]}
        (self._stage / _MANIFEST).write_text(json.dumps(written, indent=2), encoding="utf-8")
        shutil.rmtree(self._old, ignore_errors=True)
        if self._final.exists():
            self._final.rename(self._old)
        self._stage.rename(self._final)
        shutil.rmtree(self._old, ignore_errors=True)
        return written

    def abort(self) -> None:
        shutil.rmtree(self._stage, ignore_errors=True)


class RowCache:
    def __init__(self, root: Path, source_id: str) -> None:
        self._dir = Path(root) / source_id

    def manifest(self) -> dict | None:
        try:
            return json.loads((self._dir / _MANIFEST).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None

    def is_complete(self, url: str, md5: str, *, parser_version: int = 1) -> bool:
        """True if the cache was built from this file by this parser version.

        A manifest without parser_version was written by version 1.
        """
        m = self.manifest()
        return (m is not None and m.get("url") == url and m.get("md5") == md5
                and m.get("parser_version", 1) == parser_version)

    def races(self) -> list[RaceRef]:
        m = self.manifest()
        if m is None:
            return []
        races = [RaceRef(r["race_id"], r["name"], r["event_type"], r["year"], r["url"])
                 for r in m["races"]]
        return sorted(races, key=lambda r: (r.race_id, r.year))

    def rows(self, race_id: str, year: int) -> Iterator[ResultRow]:
        with (self._dir / "rows" / race_id / f"{year}.csv").open(newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader, None)
            for cells in reader:
                yield ResultRow.from_cells(cells)
