"""Committed KQL schema-script loading and local artifact validation."""

from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath
from typing import Final

from cvf_iotql.backends.base import BackendError, BackendErrorCode
from cvf_iotql.backends.kql.config import KustoConfigurationError, require_identifier

DATABASE_TEMPLATE: Final = "create_database.kql"
TABLE_SCRIPT: Final = "create_iot_telemetry.kql"
MAPPING_SCRIPT: Final = "create_iot_telemetry_mapping.kql"
_ALLOWED_SCRIPTS: Final = frozenset({DATABASE_TEMPLATE, TABLE_SCRIPT, MAPPING_SCRIPT})
_ALLOWED_CONTAINER_ROOTS: Final = (
    PurePosixPath("/kustodata/fixtures"),
    PurePosixPath("/kustodata/generated"),
)


def load_schema_script(directory: Path, name: str) -> str:
    """Read one allowlisted committed management script."""
    if name not in _ALLOWED_SCRIPTS:
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            f"schema script is not allowlisted: {name}",
        )
    path = directory / name
    try:
        script = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            f"schema script does not exist: {path}",
        ) from error
    except OSError as error:
        detail = error.strerror or type(error).__name__
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            f"cannot read schema script {path}: {detail}",
        ) from error
    if not script.strip():
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            f"schema script is empty: {path}",
        )
    return script.strip()


def render_database_script(directory: Path, database: str) -> str:
    """Render the sole validated identifier in the database template."""
    try:
        require_identifier(database, field_name="database")
    except KustoConfigurationError as error:
        raise BackendError(BackendErrorCode.CONFIGURATION, str(error)) from error
    template = load_schema_script(directory, DATABASE_TEMPLATE)
    if template.count("{{database}}") != 3:
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            "database template must contain exactly three {{database}} placeholders",
        )
    return template.replace("{{database}}", database)


def validate_container_path(path: PurePosixPath) -> None:
    """Restrict ingestion to mounted query-visible directories."""
    if not path.is_absolute() or ".." in path.parts:
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            "container ingestion path must be absolute and cannot traverse parents",
        )
    if not any(path.is_relative_to(root) for root in _ALLOWED_CONTAINER_ROOTS):
        raise BackendError(
            BackendErrorCode.CONFIGURATION,
            "container ingestion path must be under /kustodata/fixtures or "
            "/kustodata/generated",
        )


def sha256_file(path: Path) -> str:
    """Hash one local artifact without loading it entirely into memory."""
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except FileNotFoundError as error:
        raise BackendError(
            BackendErrorCode.INGESTION,
            f"ingestion source does not exist: {path}",
        ) from error
    except OSError as error:
        detail = error.strerror or type(error).__name__
        raise BackendError(
            BackendErrorCode.INGESTION,
            f"cannot read ingestion source {path}: {detail}",
        ) from error
    return digest.hexdigest()
