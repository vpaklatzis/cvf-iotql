"""Addressable SHA-256 primitives for deterministic synthetic generation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass


def canonical_json_bytes(value: object) -> bytes:
    """Encode JSON-compatible data with stable ordering and whitespace."""
    return (
        json.dumps(
            value,
            ensure_ascii=True,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode("utf-8")


def sha256_bytes(content: bytes) -> str:
    """Return the lowercase SHA-256 digest of exact bytes."""
    return hashlib.sha256(content).hexdigest()


@dataclass(frozen=True, slots=True)
class DeterministicSampler:
    """Derive independent values from a seed and named coordinates."""

    seed: int

    def __post_init__(self) -> None:
        if self.seed < 0:
            raise ValueError("seed must be non-negative")

    def fraction(self, *coordinates: object) -> float:
        """Return a stable value in the half-open range ``[0, 1)``."""
        integer = int.from_bytes(self._digest(*coordinates)[:8], "big")
        return integer / 2**64

    def bounded_integer(self, maximum_inclusive: int, *coordinates: object) -> int:
        """Return a stable integer in ``[0, maximum_inclusive]``."""
        if maximum_inclusive < 0:
            raise ValueError("maximum_inclusive must be non-negative")
        if maximum_inclusive == 0:
            return 0
        return int(self.fraction(*coordinates) * (maximum_inclusive + 1))

    def symmetric_noise(self, amplitude: float, *coordinates: object) -> float:
        """Return stable uniform noise in ``[-amplitude, amplitude)``."""
        if amplitude < 0:
            raise ValueError("amplitude must be non-negative")
        return (self.fraction(*coordinates) * 2.0 - 1.0) * amplitude

    def opaque_identifier(
        self,
        prefix: str,
        *coordinates: object,
        token_length: int = 16,
    ) -> str:
        """Return a prefix plus non-semantic lowercase hexadecimal token."""
        if not prefix or not prefix.replace("-", "").isalnum():
            raise ValueError("identifier prefix must be non-empty and alphanumeric")
        if token_length < 8 or token_length > 64:
            raise ValueError("token_length must be between 8 and 64")
        token = self._digest("identifier", prefix, *coordinates).hex()[:token_length]
        return f"{prefix}-{token}"

    def _digest(self, *coordinates: object) -> bytes:
        payload = canonical_json_bytes(
            {
                "seed": self.seed,
                "coordinates": [str(coordinate) for coordinate in coordinates],
            }
        )
        return hashlib.sha256(payload).digest()
