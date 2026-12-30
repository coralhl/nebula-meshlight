"""Policy CRUD logic."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud.common import (
    bump_state_version,
    get_network_or_404,
    get_scoped_or_404,
)
from app.errors import ApiError
from app.schemas.policy import normalize_ports


def _get_policy(db: Session, network_id: int, policy_id: int) -> models.Policy:
    return get_scoped_or_404(
        db,
        models.Policy,
        network_id,
        policy_id,
        code="policy_not_found",
        detail="Policy not found",
    )


def _check_name(
    db: Session, network_id: int, name: str, exclude_id: int | None = None
) -> None:
    query = db.query(models.Policy).filter(
        models.Policy.network_id == network_id, models.Policy.name == name
    )
    if exclude_id is not None:
        query = query.filter(models.Policy.id != exclude_id)
    if query.first():
        raise ApiError(
            409, "policy_name_conflict", "Policy with this name already exists"
        )


def _validate_group_ref(
    db: Session, network_id: int, group_id: int | None, field: str
) -> None:
    if group_id is None:
        return
    group = (
        db.query(models.Group)
        .filter(
            models.Group.id == group_id,
            models.Group.network_id == network_id,
        )
        .first()
    )
    if not group:
        raise ApiError(
            400,
            "group_not_in_network",
            f"Group {group_id} not found in network",
            fields={field: "group not in network"},
        )


def _normalized_ports(proto: str, ports: list[str]) -> list[str]:
    try:
        return normalize_ports(proto, ports)
    except ValueError as exc:
        raise ApiError(
            422,
            "validation_error",
            "Validation failed",
            fields={"ports": str(exc)},
        ) from exc


def _validate_resource_ref(
    db: Session,
    network_id: int,
    resource_id: int,
    field: str,
) -> None:
    resource = (
        db.query(models.Resource)
        .filter(
            models.Resource.id == resource_id,
            models.Resource.network_id == network_id,
        )
        .first()
    )
    if not resource:
        raise ApiError(
            400,
            "resource_not_in_network",
            f"Resource {resource_id} not found in network",
            fields={field: "resource not in network"},
        )


def _validate_resource_group_ref(
    db: Session,
    network_id: int,
    group_id: int,
    field: str,
) -> None:
    group = (
        db.query(models.ResourceGroup)
        .filter(
            models.ResourceGroup.id == group_id,
            models.ResourceGroup.network_id == network_id,
        )
        .first()
    )
    if not group:
        raise ApiError(
            400,
            "resource_group_not_in_network",
            f"Resource group {group_id} not found in network",
            fields={field: "resource group not in network"},
        )


def _validate_destination(
    db: Session,
    network_id: int,
    destination_type: str,
    dest_group_id: int | None,
    resource_id: int | None,
    resource_group_id: int | None,
) -> None:
    if destination_type == "peer_group":
        if resource_id is not None or resource_group_id is not None:
            raise ApiError(
                422,
                "validation_error",
                "Validation failed",
                fields={
                    "destination_type": "resource fields are not allowed for peer_group"
                },
            )
        _validate_group_ref(db, network_id, dest_group_id, "dest_group_id")
    elif destination_type == "resource":
        if (
            resource_id is None
            or dest_group_id is not None
            or resource_group_id is not None
        ):
            raise ApiError(
                422,
                "validation_error",
                "Validation failed",
                fields={
                    "destination_type": "resource destination requires only resource_id"
                },
            )
        _validate_resource_ref(db, network_id, resource_id, "resource_id")
    elif destination_type == "resource_group":
        if (
            resource_group_id is None
            or dest_group_id is not None
            or resource_id is not None
        ):
            raise ApiError(
                422,
                "validation_error",
                "Validation failed",
                fields={
                    "destination_type": "resource_group destination requires only resource_group_id"
                },
            )
        _validate_resource_group_ref(
            db, network_id, resource_group_id, "resource_group_id"
        )
    else:
        raise ApiError(
            422,
            "validation_error",
            "Validation failed",
            fields={"destination_type": "Unknown destination type"},
        )


def _normalized_ports(proto: str, ports: list[str]) -> list[str]:
    try:
        return normalize_ports(proto, ports)
    except ValueError as exc:
        raise ApiError(
            422,
            "validation_error",
            "Validation failed",
            fields={"ports": str(exc)},
        ) from exc


def list_policies(
    db: Session, network_id: int, *, limit: int, offset: int
) -> tuple[list[models.Policy], int]:
    get_network_or_404(db, network_id)
    query = db.query(models.Policy).filter(
        models.Policy.network_id == network_id
    )
    total = query.count()
    items = (
        query.order_by(models.Policy.id).offset(offset).limit(limit).all()
    )
    return items, total


def create_policy(
    db: Session, network_id: int, payload: schemas.PolicyCreate
) -> models.Policy:
    network = get_network_or_404(db, network_id)
    _check_name(db, network_id, payload.name)
    _validate_group_ref(db, network_id, payload.source_group_id, "source_group_id")
    _validate_destination(
        db,
        network_id,
        payload.destination_type,
        payload.dest_group_id,
        payload.resource_id,
        payload.resource_group_id,
    )

    policy = models.Policy(
        network_id=network_id,
        name=payload.name,
        description=payload.description,
        enabled=payload.enabled,
        source_group_id=payload.source_group_id,
        destination_type=payload.destination_type,
        dest_group_id=payload.dest_group_id,
        resource_id=payload.resource_id,
        resource_group_id=payload.resource_group_id,
        proto=payload.proto,
        ports=payload.ports,
    )
    db.add(policy)
    bump_state_version(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "policy_name_conflict", "Policy with this name already exists"
        ) from exc
    db.refresh(policy)
    return policy


def update_policy(
    db: Session,
    network_id: int,
    policy_id: int,
    payload: schemas.PolicyUpdate,
) -> models.Policy:
    policy = _get_policy(db, network_id, policy_id)
    network = get_network_or_404(db, network_id)
    changes = payload.model_dump(exclude_unset=True)

    if "name" in changes and changes["name"] != policy.name:
        _check_name(db, network_id, changes["name"], exclude_id=policy_id)

    final_source = changes.get("source_group_id", policy.source_group_id)
    final_dest_type = changes.get(
        "destination_type", policy.destination_type
    )
    final_dest_group = changes.get("dest_group_id", policy.dest_group_id)
    final_resource = changes.get("resource_id", policy.resource_id)
    final_resource_group = changes.get(
        "resource_group_id", policy.resource_group_id
    )
    _validate_group_ref(db, network_id, final_source, "source_group_id")
    _validate_destination(
        db,
        network_id,
        final_dest_type,
        final_dest_group,
        final_resource,
        final_resource_group,
    )

    final_proto = changes.get("proto", policy.proto)
    final_ports = changes.get("ports", policy.ports)
    normalized_ports = _normalized_ports(final_proto, final_ports)

    for field in ("name", "description", "enabled"):
        if field in changes:
            setattr(policy, field, changes[field])
    policy.source_group_id = final_source
    policy.destination_type = final_dest_type
    policy.dest_group_id = final_dest_group
    policy.resource_id = final_resource
    policy.resource_group_id = final_resource_group
    policy.proto = final_proto
    policy.ports = normalized_ports

    bump_state_version(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "policy_name_conflict", "Policy with this name already exists"
        ) from exc
    db.refresh(policy)
    return policy


def delete_policy(db: Session, network_id: int, policy_id: int) -> None:
    policy = _get_policy(db, network_id, policy_id)
    network = get_network_or_404(db, network_id)
    bump_state_version(network)
    db.delete(policy)
    db.commit()
