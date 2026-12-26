"""Stable hashes for cross-repository research artifacts."""

from __future__ import annotations

from collections.abc import Mapping, Set
import copy
import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_file(path: str | Path | None) -> str | None:
    if path is None:
        return None
    target = Path(path)
    if not target.is_file():
        return None
    digest = hashlib.sha256()
    with target.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_json_payload(payload: Any) -> str:
    serialized = json.dumps(
        _canonical_json_value(payload),
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def sha256_json_payload_without_fields(
    payload: Any,
    *field_paths: tuple[str, ...],
) -> str:
    """Hash structured data after removing declared non-semantic metadata."""

    normalized = copy.deepcopy(payload)
    for field_path in field_paths:
        if not field_path:
            continue
        cursor = normalized
        for key in field_path[:-1]:
            if not isinstance(cursor, dict) or key not in cursor:
                cursor = None
                break
            cursor = cursor[key]
        if isinstance(cursor, dict):
            cursor.pop(field_path[-1], None)
    return sha256_json_payload(normalized)


def _canonical_json_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        items = [
            [_canonical_json_value(key), _canonical_json_value(item)]
            for key, item in value.items()
        ]
        items.sort(
            key=lambda pair: json.dumps(
                pair[0],
                ensure_ascii=True,
                separators=(",", ":"),
                sort_keys=True,
            )
        )
        return {"__mapping__": items}
    if isinstance(value, tuple):
        return {"__tuple__": [_canonical_json_value(item) for item in value]}
    if isinstance(value, list):
        return [_canonical_json_value(item) for item in value]
    if isinstance(value, Set) and not isinstance(value, (str, bytes, bytearray)):
        items = [_canonical_json_value(item) for item in value]
        return {
            "__set__": sorted(
                items,
                key=lambda item: json.dumps(
                    item,
                    ensure_ascii=True,
                    separators=(",", ":"),
                    sort_keys=True,
                ),
            )
        }
    if isinstance(value, Path):
        return {"__path__": value.as_posix()}
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return {
        "__type__": f"{type(value).__module__}.{type(value).__qualname__}",
        "__repr__": repr(value),
    }
