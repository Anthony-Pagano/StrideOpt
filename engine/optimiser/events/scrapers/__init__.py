"""Race-result sources and the registry that maps a source id to its adapter."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from optimiser.events.scrapers.http import PoliteClient
from optimiser.events.scrapers.zenodo import ZenodoCsvSource
from optimiser.events.scrapers.zenodo_ironman import ZenodoIronman
from optimiser.events.scrapers.zenodo_marathons import ZenodoMarathons

SOURCES: Mapping[str, type[ZenodoCsvSource]] = {
    ZenodoIronman.source_id: ZenodoIronman,
    ZenodoMarathons.source_id: ZenodoMarathons,
}


def get_source(source_id: str, cache_root: Path, client: PoliteClient | None = None, *,
               md5: str | None = None) -> ZenodoCsvSource:
    """Build the adapter for source_id; md5 overrides the pinned checksum (tests only)."""
    try:
        cls = SOURCES[source_id]
    except KeyError:
        raise ValueError(
            f"unknown source {source_id!r}; known: {', '.join(sorted(SOURCES))}") from None
    return cls(cache_root, client, md5=md5)
