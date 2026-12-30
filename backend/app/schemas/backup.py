"""Backup export/import schemas."""

from pydantic import BaseModel, Field

from .common import SchemaModel


class BackupPassphrase(SchemaModel):
    passphrase: str = Field(min_length=8, max_length=256)


class BackupStatus(BaseModel):
    format_version: int = 1
    instance_empty: bool
    can_import: bool
    counts: dict[str, int]


class BackupImportResponse(BaseModel):
    imported: dict[str, int]
    message: str = "Import completed; sign in with the imported instance credentials"
