"""Encrypted instance backup export and import."""

import hashlib
import io
import json
import logging
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath

from sqlalchemy import DateTime, delete, select, text, update
from sqlalchemy.orm import Session

from app import models
from app.errors import ApiError
from app.utils.backup_crypto import (
    BackupCryptoError,
    decrypt_archive,
    encrypt_archive,
)
from app.utils.crypto import SecretError, decrypt_secret, encrypt_secret

logger = logging.getLogger(__name__)

FORMAT_NAME = "nebula-meshlight-backup"
FORMAT_VERSION = 1
MAX_ARCHIVE_BYTES = 50 * 1024 * 1024

# Dataset name -> ORM model. Order is also a valid insert order.
DATASETS = [
    ("users", models.User),
    ("cas", models.CA),
    ("networks", models.Network),
    ("peer_cert_blocklist", models.PeerCertBlocklist),
    ("nodes", models.Node),
    ("groups", models.Group),
    ("node_groups", models.NodeGroup),
    ("setup_keys", models.SetupKey),
    ("resources", models.Resource),
    ("resource_groups", models.ResourceGroup),
    ("resource_group_members", models.ResourceGroupMember),
    ("policies", models.Policy),
    ("routes", models.Route),
    ("route_groups", models.RouteGroup),
    ("dns_records", models.DnsRecord),
    ("system_settings", models.SystemSettings),
    ("user_totp", models.UserTotp),
    ("user_recovery_codes", models.UserRecoveryCode),
    ("user_network_permissions", models.UserNetworkPermission),
    ("invitations", models.Invitation),
    ("api_tokens", models.ApiToken),
]
DATASET_MAP = dict(DATASETS)
DATASET_PATHS = {name: f"data/{name}.json" for name, _ in DATASETS}
# New optional datasets may be absent from archives created by older releases.
OPTIONAL_DATASETS = {"peer_cert_blocklist", "api_tokens"}

BUSINESS_MODELS = [
    models.CA,
    models.Network,
    models.Node,
    models.Group,
    models.Policy,
    models.Route,
    models.DnsRecord,
    models.Resource,
    models.ResourceGroup,
    models.SetupKey,
    models.Invitation,
]

COUNT_KEYS = [
    ("cas", "cas"),
    ("networks", "networks"),
    ("peers", "nodes"),
    ("groups", "groups"),
    ("policies", "policies"),
    ("routes", "routes"),
    ("dns_records", "dns_records"),
    ("resources", "resources"),
    ("resource_groups", "resource_groups"),
    ("setup_keys", "setup_keys"),
    ("users", "users"),
    ("invitations", "invitations"),
]

SERIAL_TABLES = [
    "users",
    "ca",
    "networks",
    "peer_cert_blocklist",
    "nodes",
    "groups",
    "setup_keys",
    "policies",
    "resources",
    "resource_groups",
    "routes",
    "dns_records",
    "system_settings",
    "user_totp",
    "user_recovery_codes",
    "user_network_permissions",
    "invitations",
    "api_tokens",
]


def _json_value(value):
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return value


def _export_rows(db: Session, model, transform=None) -> list[dict]:
    table = model.__table__
    query = select(table)
    if table.primary_key.columns:
        query = query.order_by(*table.primary_key.columns)
    rows = db.execute(query).mappings().all()
    result: list[dict] = []
    for row in rows:
        item = {column.name: _json_value(row[column.name]) for column in table.columns}
        if transform is not None:
            item = transform(item)
        result.append(item)
    return result


def _decrypt_required(value: str | None, label: str) -> str | None:
    if value is None:
        return None
    try:
        return decrypt_secret(value)
    except SecretError as exc:
        raise ApiError(
            500,
            "backup_export_failed",
            f"Cannot decrypt {label} for export",
        ) from exc


def instance_counts(db: Session) -> dict[str, int]:
    counts: dict[str, int] = {}
    for key, dataset_name in COUNT_KEYS:
        model = DATASET_MAP[dataset_name]
        counts[key] = db.query(model).count()
    return counts


def instance_is_empty(db: Session, actor: models.User) -> bool:
    for model in BUSINESS_MODELS:
        if db.query(model).count() > 0:
            return False
    users = db.query(models.User).all()
    return len(users) == 1 and users[0].id == actor.id


def backup_status(db: Session, actor: models.User) -> dict:
    empty = instance_is_empty(db, actor)
    return {
        "format_version": FORMAT_VERSION,
        "instance_empty": empty,
        "can_import": empty,
        "counts": instance_counts(db),
    }


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(data) -> bytes:
    return json.dumps(
        data, ensure_ascii=False, indent=2, sort_keys=True
    ).encode("utf-8")


def build_backup_archive(db: Session) -> bytes:
    """Serialize the instance into an unencrypted ZIP payload."""
    files: dict[str, bytes] = {}
    ca_files: dict[str, str] = {}

    def ca_meta_transform(item: dict) -> dict:
        item.pop("crt", None)
        item.pop("key", None)
        return item

    def totp_transform(item: dict) -> dict:
        secret = _decrypt_required(item.pop("secret_encrypted", None), "TOTP secret")
        item["secret"] = secret
        return item

    def settings_transform(item: dict) -> dict:
        secret = _decrypt_required(
            item.pop("secret_key_encrypted", None), "settings SECRET_KEY"
        )
        item["secret_key"] = secret
        return item

    serialized: dict[str, list[dict]] = {}
    for name, model in DATASETS:
        transform = None
        if name == "cas":
            transform = ca_meta_transform
        elif name == "user_totp":
            transform = totp_transform
        elif name == "system_settings":
            transform = settings_transform
        rows = _export_rows(db, model, transform=transform)
        serialized[name] = rows
        files[DATASET_PATHS[name]] = _json_bytes(rows)

    # CA certificates and decrypted private keys are separate archive files.
    table = models.CA.__table__
    ca_rows = db.execute(select(table).order_by(table.c.id)).mappings().all()
    for row in ca_rows:
        ca_id = row["id"]
        crt_path = f"ca/{ca_id}.crt"
        key_path = f"ca/{ca_id}.key"
        key_plain = _decrypt_required(row["key"], "CA private key")
        if key_plain is None:
            raise ApiError(500, "backup_export_failed", "CA private key is missing")
        files[crt_path] = str(row["crt"]).encode("utf-8")
        files[key_path] = key_plain.encode("utf-8")
        ca_files[str(ca_id)] = {"crt": crt_path, "key": key_path}

    manifest = {
        "format": FORMAT_NAME,
        "format_version": FORMAT_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "counts": {
            key: len(serialized[dataset_name])
            for key, dataset_name in COUNT_KEYS
        },
        "ca_files": ca_files,
        "files": {path: _sha256(data) for path, data in sorted(files.items())},
    }
    files["manifest.json"] = _json_bytes(manifest)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            archive.writestr(path, files[path])
    return buffer.getvalue()


def export_backup_archive(db: Session, passphrase: str) -> bytes:
    payload = build_backup_archive(db)
    return encrypt_archive(payload, passphrase)


def _archive_error(detail: str = "Backup archive is invalid") -> ApiError:
    return ApiError(400, "invalid_backup", detail)


def _read_archive_files(payload: bytes) -> dict[str, bytes]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except (zipfile.BadZipFile, OSError) as exc:
        raise _archive_error() from exc
    files: dict[str, bytes] = {}
    total_size = 0
    with archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.filename
            path = PurePosixPath(name)
            if (
                name.startswith("/")
                or "\\" in name
                or ".." in path.parts
                or not (
                    name == "manifest.json"
                    or (
                        len(path.parts) == 2
                        and path.parts[0] in ("data", "ca")
                    )
                )
            ):
                raise _archive_error("Unexpected file in backup archive")
            total_size += info.file_size
            if info.file_size > MAX_ARCHIVE_BYTES or total_size > MAX_ARCHIVE_BYTES:
                raise _archive_error("Backup file is too large")
            files[name] = archive.read(info)
    return files


def _parse_manifest(files: dict[str, bytes]) -> dict:
    if "manifest.json" not in files:
        raise _archive_error("Backup manifest is missing")
    try:
        manifest = json.loads(files["manifest.json"].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _archive_error("Backup manifest is corrupted") from exc
    if not isinstance(manifest, dict):
        raise _archive_error("Backup manifest is invalid")
    if (
        manifest.get("format") != FORMAT_NAME
        or manifest.get("format_version") != FORMAT_VERSION
    ):
        raise _archive_error("Unsupported backup format")
    manifest_files = manifest.get("files")
    if not isinstance(manifest_files, dict):
        raise _archive_error("Backup manifest is invalid")
    expected = set(manifest_files) | {"manifest.json"}
    if set(files) != expected:
        raise _archive_error("Backup archive contents do not match manifest")
    for path, digest in manifest_files.items():
        if not isinstance(path, str) or not isinstance(digest, str):
            raise _archive_error("Backup manifest is invalid")
        data = files.get(path)
        if data is None or _sha256(data) != digest:
            raise _archive_error("Backup archive checksum mismatch")
    return manifest


def _parse_archive_payload(payload: bytes) -> dict:
    files = _read_archive_files(payload)
    manifest = _parse_manifest(files)
    datasets: dict[str, list[dict]] = {}
    for name, _model in DATASETS:
        path = DATASET_PATHS[name]
        if path not in files:
            if name in OPTIONAL_DATASETS:
                datasets[name] = []
                continue
            raise _archive_error(f"Backup dataset is missing: {name}")
        try:
            data = json.loads(files[path].decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _archive_error(f"Backup dataset is corrupted: {name}") from exc
        if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
            raise _archive_error(f"Backup dataset is invalid: {name}")
        allowed = set(DATASET_MAP[name].__table__.columns.keys())
        if name == "cas":
            allowed -= {"crt", "key"}
        elif name == "user_totp":
            allowed = (allowed - {"secret_encrypted"}) | {"secret"}
        elif name == "system_settings":
            allowed = (allowed - {"secret_key_encrypted"}) | {"secret_key"}
        for row in data:
            if not set(row).issubset(allowed):
                raise _archive_error(f"Backup dataset has unknown fields: {name}")
        datasets[name] = data

    ca_map: dict[int, tuple[str, str]] = {}
    for ca_id_str, entry in (manifest.get("ca_files") or {}).items():
        if not str(ca_id_str).isdigit() or not isinstance(entry, dict):
            raise _archive_error("Backup manifest ca_files is invalid")
        crt_path = entry.get("crt")
        key_path = entry.get("key")
        if crt_path not in files or key_path not in files:
            raise _archive_error("Backup CA files are missing")
        try:
            crt = files[crt_path].decode("utf-8")
            key = files[key_path].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise _archive_error("Backup CA files are corrupted") from exc
        ca_map[int(ca_id_str)] = (crt, key)
    for ca in datasets["cas"]:
        if ca.get("id") not in ca_map:
            raise _archive_error("Backup CA files are missing")
    users = datasets["users"]
    if not any(
        user.get("role") == "system_admin" or user.get("is_admin")
        for user in users
    ):
        raise _archive_error("Backup must contain a system administrator")
    return {
        "datasets": datasets,
        "ca_map": ca_map,
        "manifest": manifest,
    }


def _parse_datetime(value) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _prepare_rows(table, rows: list[dict]) -> list[dict]:
    prepared: list[dict] = []
    for row in rows:
        converted: dict = {}
        for column in table.columns:
            name = column.name
            if name not in row:
                converted[name] = None
                continue
            value = row[name]
            if value is not None and isinstance(column.type, DateTime):
                try:
                    value = _parse_datetime(value)
                except (TypeError, ValueError) as exc:
                    raise _archive_error("Backup datetime value is invalid") from exc
            converted[name] = value
        prepared.append(converted)
    return prepared


def _prepare_datasets(parsed: dict) -> dict[str, list[dict]]:
    datasets = parsed["datasets"]
    ca_map = parsed["ca_map"]
    prepared: dict[str, list[dict]] = {}

    # CA rows: metadata from JSON + cert/key from separate archive files.
    ca_rows = []
    for row in datasets["cas"]:
        if "id" not in row or "name" not in row:
            raise _archive_error("Backup CA metadata is invalid")
        crt, key = ca_map[row["id"]]
        item = dict(row)
        item["crt"] = crt
        try:
            item["key"] = encrypt_secret(key)
        except Exception as exc:  # noqa: BLE001
            raise _archive_error("Backup CA key is invalid") from exc
        ca_rows.append(item)
    prepared["cas"] = _prepare_rows(models.CA.__table__, ca_rows)

    users_table = models.User.__table__
    prepared["users"] = _prepare_rows(users_table, datasets["users"])

    for name, model in DATASETS:
        if name in ("cas", "users"):
            continue
        rows = datasets[name]
        if name == "user_totp":
            converted = []
            for row in rows:
                secret = row.get("secret")
                if not secret:
                    raise _archive_error("Backup TOTP secret is missing")
                item = dict(row)
                item.pop("secret", None)
                item["secret_encrypted"] = encrypt_secret(secret)
                converted.append(item)
            rows = converted
        elif name == "system_settings":
            converted = []
            for row in rows:
                item = dict(row)
                secret_key = item.pop("secret_key", None)
                item.pop("secret_key_encrypted", None)
                item["secret_key_encrypted"] = (
                    encrypt_secret(secret_key) if secret_key is not None else None
                )
                converted.append(item)
            rows = converted
        prepared[name] = _prepare_rows(model.__table__, rows)
    return prepared


def _clear_instance(db: Session) -> None:
    db.execute(update(models.AuditEvent).values(user_id=None))
    db.execute(delete(models.ApiToken))
    db.execute(delete(models.Invitation))
    db.execute(delete(models.UserRecoveryCode))
    db.execute(delete(models.UserTotp))
    db.execute(delete(models.UserNetworkPermission))
    db.execute(delete(models.SetupKey))
    db.execute(delete(models.Policy))
    db.execute(delete(models.ResourceGroupMember))
    db.execute(delete(models.Resource))
    db.execute(delete(models.ResourceGroup))
    db.execute(delete(models.RouteGroup))
    db.execute(delete(models.Route))
    db.execute(delete(models.DnsRecord))
    db.execute(delete(models.NodeGroup))
    db.execute(delete(models.Node))
    db.execute(delete(models.Group))
    db.execute(delete(models.PeerCertBlocklist))
    db.execute(delete(models.Network))
    db.execute(delete(models.CA))
    db.execute(delete(models.SystemSettings))
    db.execute(delete(models.User))


def _reset_sequences(db: Session) -> None:
    if db.bind is None or db.bind.dialect.name != "postgresql":
        return
    for table_name in SERIAL_TABLES:
        db.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {table_name}), 0) + 1, false)"
            )
        )


def import_backup_archive(
    db: Session,
    actor: models.User,
    blob: bytes,
    passphrase: str,
) -> dict[str, int]:
    if not blob:
        raise _archive_error("Backup file is empty")
    if len(blob) > MAX_ARCHIVE_BYTES:
        raise ApiError(413, "backup_too_large", "Backup file is too large")
    if not instance_is_empty(db, actor):
        raise ApiError(
            409,
            "instance_not_empty",
            "Import is allowed only into an empty instance",
        )
    try:
        payload = decrypt_archive(blob, passphrase)
    except BackupCryptoError as exc:
        raise ApiError(
            400,
            "backup_decrypt_failed",
            "Invalid passphrase or corrupted backup archive",
        ) from exc
    parsed = _parse_archive_payload(payload)
    if not instance_is_empty(db, actor):
        raise ApiError(
            409,
            "instance_not_empty",
            "Import is allowed only into an empty instance",
        )
    prepared = _prepare_datasets(parsed)
    try:
        _clear_instance(db)
        for name, model in DATASETS:
            rows = prepared[name]
            if rows:
                db.execute(model.__table__.insert(), rows)
        _reset_sequences(db)
        db.commit()
    except ApiError:
        db.rollback()
        raise
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        logger.warning("backup import failed: %s", type(exc).__name__)
        raise _archive_error("Backup data cannot be imported") from exc
    return {
        key: len(prepared[dataset_name])
        for key, dataset_name in COUNT_KEYS
    }
