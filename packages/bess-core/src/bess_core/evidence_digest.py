"""Evidence digests stable across PostgreSQL JSONB storage."""

from hashlib import sha256
import json


def _normalize_zero(value):
    # PostgreSQL jsonb drops the sign on zero when persisting evidence.
    if type(value) is float and value == 0.0:
        return 0.0
    if isinstance(value, dict):
        return {key: _normalize_zero(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_normalize_zero(item) for item in value]
    return value


def canonical_digest(data):
    return sha256(json.dumps(_normalize_zero(data), sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()
