"""Generic source for one large CSV on zenodo.org: stream once, verify, cache.

Subclasses set source_id, url, md5, attribution and required_columns and
implement map_record, which turns one raw record into a normalised
(RaceRef, ResultRow) or raises RowExcluded. The body is read in chunks and
parsed line by line, so memory stays flat. Rows reach the anonymised row cache
only; the log line and every error carry counts and ids, never row contents.

A record with a line break inside a cell is malformed: an unbalanced quote
makes the CSV reader merge physical lines, and the merged cell could carry
names or bibs into a race name. The URL is fixed per subclass; only the
checksum can be overridden, and only by tests.
"""

from __future__ import annotations

import codecs
import csv
import hashlib
import logging
from collections.abc import Iterator, Mapping
from datetime import date
from pathlib import Path

from optimiser.events.scrapers.base import RaceRef, ResultRow, RowExcluded
from optimiser.events.scrapers.cache import RowCache, RowCacheWriter
from optimiser.events.scrapers.http import FetchError, PoliteClient

log = logging.getLogger("optimiser.events.scrapers")


class ChecksumMismatch(FetchError):
    """The downloaded file's md5 differs from the pinned one."""


def _lines(chunks: Iterator[bytes], digest) -> Iterator[str]:
    """Decode chunks as UTF-8 and yield lines with endings kept; hash the raw bytes."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    pending = ""
    first = True
    for chunk in chunks:
        digest.update(chunk)
        text = decoder.decode(chunk)
        if first and text:
            text = text.removeprefix("﻿")
            first = False
        pending += text
        *lines, pending = pending.split("\n")
        for line in lines:
            yield line + "\n"
    pending += decoder.decode(b"", final=True)
    if first:
        pending = pending.removeprefix("﻿")
    if pending:
        yield pending


class ZenodoCsvSource:
    source_id: str
    url: str
    md5: str
    attribution: str
    required_columns: tuple[str, ...]  # every column map_record reads
    parser_version: int = 1  # raise it when map_record changes; older caches are refetched

    def __init__(self, cache_root: Path, client: PoliteClient | None = None, *,
                 md5: str | None = None) -> None:
        self._root = Path(cache_root)
        self._client = client
        if md5 is not None:
            self.md5 = md5

    def map_record(self, record: Mapping[str, str]) -> tuple[RaceRef, ResultRow]:
        raise NotImplementedError

    def materialise(self) -> dict:
        cache = RowCache(self._root, self.source_id)
        if cache.is_complete(self.url, self.md5, parser_version=self.parser_version):
            manifest = cache.manifest()
            assert manifest is not None
            return manifest
        if self._client is None:
            raise FetchError(
                f"no up-to-date cache for {self.source_id}; run the fetch command to download it")
        writer = RowCacheWriter(self._root, self.source_id)
        try:
            manifest = self._download(writer)
            written = writer.commit(manifest)
        except BaseException:
            writer.abort()
            raise
        c = manifest["counts"]
        log.info("%s: read=%d kept=%d excluded=%s", self.source_id, c["read"], c["kept"],
                 c["excluded"])
        return written

    def _download(self, writer: RowCacheWriter) -> dict:
        assert self._client is not None
        digest = hashlib.md5()
        read = kept = 0
        excluded: dict[str, int] = {}
        with self._client.stream(self.url) as chunks:
            reader = csv.DictReader(_lines(chunks, digest))
            try:
                if not set(self.required_columns) <= set(reader.fieldnames or ()):
                    raise FetchError(
                        f"{self.source_id}: the file's header is missing expected columns")
                for record in reader:
                    read += 1
                    try:
                        if None in record or None in record.values():
                            raise RowExcluded("malformed")
                        if any("\n" in v or "\r" in v for v in record.values()):
                            raise RowExcluded("malformed")
                        race, row = self.map_record(record)
                    except RowExcluded as exc:
                        excluded[exc.reason] = excluded.get(exc.reason, 0) + 1
                    except Exception:  # message may hold row content: discard it
                        excluded["malformed"] = excluded.get("malformed", 0) + 1
                    else:
                        writer.add(race, row)
                        kept += 1
            except csv.Error:  # its message could quote the file: replace it
                raise FetchError(f"{self.source_id}: the file is not readable as CSV") from None
        actual = digest.hexdigest()
        if actual != self.md5:
            raise ChecksumMismatch(
                f"{self.source_id}: expected md5 {self.md5} but got {actual}; "
                "the published file has changed")
        return {"source_id": self.source_id, "url": self.url, "md5": actual,
                "parser_version": self.parser_version,
                "fetched_on": date.today().isoformat(), "attribution": self.attribution,
                "counts": {"read": read, "kept": kept, "excluded": excluded}}

    def list_races(self) -> list[RaceRef]:
        self.materialise()
        return RowCache(self._root, self.source_id).races()

    def fetch_results(self, race: RaceRef) -> Iterator[ResultRow]:
        self.materialise()
        return RowCache(self._root, self.source_id).rows(race.race_id, race.year)
