"""Command line: fetch a source into the row cache, or list what the cache holds."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx

from optimiser.events.scrapers import SOURCES, get_source
from optimiser.events.scrapers.cache import RowCache
from optimiser.events.scrapers.http import FetchError, PoliteClient
from optimiser.events.scrapers.settings import load_real_data_settings


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m optimiser.events.scrapers")
    sub = p.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fetch", help="download a source into the row cache")
    f.add_argument("--source", required=True)
    f.add_argument("--scraped-dir", type=Path, default=Path("data/scraped"))
    f.add_argument("--contact", default=None)
    f.add_argument("--min-interval", type=float,
                   default=load_real_data_settings().fetch_min_interval_s)
    i = sub.add_parser("inventory", help="list the races in a cached source")
    i.add_argument("--source", required=True)
    i.add_argument("--scraped-dir", type=Path, default=Path("data/scraped"))
    return p


def _fetch(args: argparse.Namespace, transport: httpx.BaseTransport | None,
           sleep: Callable[[float], None], md5: str | None) -> int:
    contact = args.contact or os.environ.get("STRIDEOPT_CONTACT", "")
    client = PoliteClient(contact=contact, min_interval_s=args.min_interval,
                          transport=transport, sleep=sleep)
    try:
        source = get_source(args.source, args.scraped_dir, client, md5=md5)
        manifest = source.materialise()
    finally:
        client.close()
    print(json.dumps(manifest["counts"]))
    return 0


def _inventory(args: argparse.Namespace) -> int:
    if args.source not in SOURCES:
        get_source(args.source, args.scraped_dir)  # raises the unknown-source ValueError
    manifest = RowCache(args.scraped_dir, args.source).manifest()
    if manifest is None:
        raise FetchError(f"no cache for {args.source}; run the fetch command first")
    by_race: dict[str, list[dict]] = {}
    for entry in manifest["races"]:
        by_race.setdefault(entry["race_id"], []).append(entry)
    for race_id in sorted(by_race):
        entries = sorted(by_race[race_id], key=lambda e: e["year"])
        latest = entries[-1]
        print("\t".join([race_id, latest["name"], latest["event_type"],
                         str(entries[0]["year"]), str(latest["year"]), str(len(entries)),
                         str(sum(e["rows"] for e in entries))]))
    return 0


def main(argv: Sequence[str] | None = None, *, transport: httpx.BaseTransport | None = None,
         sleep: Callable[[float], None] = time.sleep, md5: str | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "fetch":
            return _fetch(args, transport, sleep, md5)
        return _inventory(args)
    except (FetchError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
