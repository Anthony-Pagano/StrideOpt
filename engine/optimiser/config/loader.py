"""Labelled configuration loader: every constant carries value, status and source."""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass, replace
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import yaml

Status = Literal["decision", "assumption", "evidence"]

_STATUSES = ("decision", "assumption", "evidence")
_KEYS = {"value", "status", "source"}


class ConfigError(ValueError):
    """A configuration problem; the message names the offending parameter."""


@dataclass(frozen=True)
class Param:
    name: str
    value: Any
    status: Status
    source: str


class Config:
    def __init__(self, params: Mapping[str, Param]) -> None:
        self._params = dict(params)

    def param(self, name: str) -> Param:
        try:
            return self._params[name]
        except KeyError:
            raise ConfigError(f"unknown config parameter: {name!r}") from None

    def value(self, name: str) -> Any:
        return copy.deepcopy(self.param(name).value)

    def with_values(self, overrides: Mapping[str, Any]) -> Config:
        params = dict(self._params)
        for name, value in overrides.items():
            params[name] = replace(self.param(name), value=copy.deepcopy(value))
        return Config(params)

    def provenance(self) -> list[Param]:
        return [self._params[k] for k in sorted(self._params)]


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects a mapping with a repeated key, at any depth."""


def _construct_unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    seen: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in seen:
            raise ConfigError(f"config repeats the key {key!r}")
        seen.add(key)
    return loader.construct_mapping(node, deep=True)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping)


def _parse_entry(name: str, entry: Any) -> Param:
    if not isinstance(entry, dict):
        raise ConfigError(f"config parameter {name!r}: entry must be a mapping")
    keys = set(entry)
    if keys != _KEYS:
        raise ConfigError(
            f"config parameter {name!r}: keys must be exactly value, status, source "
            f"(missing: {sorted(_KEYS - keys)}, unexpected: {sorted(map(str, keys - _KEYS))})"
        )
    status = entry["status"]
    if status not in _STATUSES:
        raise ConfigError(
            f"config parameter {name!r}: status {status!r} is not one of {list(_STATUSES)}"
        )
    source = entry["source"]
    if not isinstance(source, str) or not source.strip():
        raise ConfigError(f"config parameter {name!r}: source must be a non-empty string")
    return Param(name=name, value=entry["value"], status=status, source=source)


def load_config(path: Path | None = None) -> Config:
    if path is None:
        text = (resources.files("optimiser.config") / "physio_v1.yaml").read_text(
            encoding="utf-8"
        )
    else:
        text = Path(path).read_text(encoding="utf-8")
    try:
        data = yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as exc:
        raise ConfigError(f"config is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("config top level must be a mapping of parameter name to entry")
    return Config({str(n): _parse_entry(str(n), e) for n, e in data.items()})
