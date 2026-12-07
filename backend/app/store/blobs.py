"""Compressed JSON blobs for large result arrays."""

from __future__ import annotations

import gzip
import json
from typing import Any


def pack(value: Any) -> bytes:
    return gzip.compress(
        json.dumps(value, separators=(",", ":"), allow_nan=False).encode(), compresslevel=6
    )


def unpack(blob: bytes) -> Any:
    return json.loads(gzip.decompress(blob))
