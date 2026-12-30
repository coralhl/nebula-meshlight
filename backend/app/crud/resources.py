"""Resource and resource group CRUD logic."""

import ipaddress

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud.common import (
    bump_state_version,
    get_network_or_404,
    get_scoped_or_404,
)
from app.errors import ApiError
from app.schemas.resource import normalize_resource_value


def effective_cidr(resource: models.Resource) -> str:
    if resource.kind == "ip":
        return f"{resource.value}/32"
    return resource.value


def get_resource(db: Session, network_id: int, resource_id: int) -> models.Resource:
    return get_scoped_or_404(
        db,
        models.Resource,
        network_id,
        resource_id,
        code="resource_not_found",
        detail="Resource not found",
    )


def _get_group(
    db: Session, network_id: int, group_id: int
) -> models.ResourceGroup:
    return get_scoped_or_404(
        db,
        models.ResourceGroup,
        network_id,
        group_id,
        code="resource_group_not_found",
        detail="Resource group not found",
    )


def _check_name(
    db: Session, network_id: int, name: str, exclude_id: int | None = None
) -> None:
    query = db.query(models.Resource).filter(
        models.Resource.network_id == network_id,
        models.Resource.name == name,
    )
    if exclude_id is not None:
        query = query.filter(models.Resource.id != exclude_id)
    if query.first():
        raise ApiError(
            409, "resource_name_conflict", "Resource with this name already exists"
        )


def _check_group_name(
    db: Session, network_id: int, name: str, exclude_id: int | None = None
) -> None:
    query = db.query(models.ResourceGroup).filter(
        models.ResourceGroup.network_id == network_id,
        models.ResourceGroup.name == name,
    )
    if exclude_id is not None:
        query = query.filter(models.ResourceGroup.id != exclude_id)
    if query.first():
        raise ApiError(
            409,
            "resource_group_name_conflict",
            "Resource group with this name already exists",
        )


def _validate_via_peer(db: Session, network_id: int, peer_id: int) -> None:
    peer = (
        db.query(models.Node)
        .filter(
            models.Node.id == peer_id,
            models.Node.network_id == network_id,
            models.Node.status != "revoked",
        )
        .first()
    )
    if not peer:
        raise ApiError(
            400, "via_peer_not_found", "Via peer not found in network"
        )


def _get_resource_groups(
    db: Session, network_id: int, group_ids: list[int]
) -> list[models.ResourceGroup]:
    unique_ids = sorted(set(group_ids))
    if not unique_ids:
        return []
    groups = (
        db.query(models.ResourceGroup)
        .filter(
            models.ResourceGroup.network_id == network_id,
            models.ResourceGroup.id.in_(unique_ids),
        )
        .all()
    )
    by_id = {group.id: group for group in groups}
    missing = [group_id for group_id in unique_ids if group_id not in by_id]
    if missing:
        raise ApiError(
            400,
            "resource_group_not_in_network",
            f"Resource groups not found in network: {missing}",
        )
    return [by_id[group_id] for group_id in unique_ids]


def _validate_value(
    kind: str, value: str, network: models.Network
) -> str:
    try:
        normalized = normalize_resource_value(kind, value)
    except ValueError as exc:
        raise ApiError(
            422,
            "validation_error",
            "Validation failed",
            fields={"value": str(exc)},
        ) from exc
    effective = ipaddress.IPv4Network(
        f"{normalized}/32" if kind == "ip" else normalized, strict=True
    )
    if effective.overlaps(ipaddress.IPv4Network(network.cidr, strict=True)):
        raise ApiError(
            400,
            "resource_overlaps_network",
            "Resource CIDR overlaps the overlay network CIDR",
        )
    return normalized


def _check_conflicts(
    db: Session,
    network_id: int,
    kind: str,
    value: str,
    enabled: bool,
    exclude_id: int | None = None,
) -> None:
    if not enabled:
        return
    effective = ipaddress.IPv4Network(
        f"{value}/32" if kind == "ip" else value, strict=True
    )
    query = db.query(models.Resource).filter(
        models.Resource.network_id == network_id,
        models.Resource.enabled.is_(True),
    )
    if exclude_id is not None:
        query = query.filter(models.Resource.id != exclude_id)
    for existing in query.all():
        existing_cidr = ipaddress.IPv4Network(
            effective_cidr(existing), strict=True
        )
        if effective.overlaps(existing_cidr):
            raise ApiError(
                409,
                "resource_conflict",
                "Resource conflicts with another enabled resource",
            )


def list_resources(
    db: Session, network_id: int, *, limit: int, offset: int
) -> tuple[list[models.Resource], int]:
    get_network_or_404(db, network_id)
    query = db.query(models.Resource).filter(
        models.Resource.network_id == network_id
    )
    total = query.count()
    items = (
        query.order_by(models.Resource.id).offset(offset).limit(limit).all()
    )
    return items, total


def create_resource(
    db: Session, network_id: int, payload: schemas.ResourceCreate
) -> models.Resource:
    network = get_network_or_404(db, network_id)
    value = _validate_value(payload.kind, payload.value, network)
    _validate_via_peer(db, network_id, payload.via_peer_id)
    groups = _get_resource_groups(db, network_id, payload.resource_group_ids)
    _check_name(db, network_id, payload.name)
    _check_conflicts(db, network_id, payload.kind, value, payload.enabled)

    resource = models.Resource(
        network_id=network_id,
        name=payload.name,
        description=payload.description,
        kind=payload.kind,
        value=value,
        via_peer_id=payload.via_peer_id,
        enabled=payload.enabled,
    )
    resource.resource_groups = groups
    db.add(resource)
    bump_state_version(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "resource_name_conflict", "Resource with this name already exists"
        ) from exc
    db.refresh(resource)
    return resource


def update_resource(
    db: Session,
    network_id: int,
    resource_id: int,
    payload: schemas.ResourceUpdate,
) -> models.Resource:
    resource = get_resource(db, network_id, resource_id)
    network = get_network_or_404(db, network_id)

    if "kind" in payload.model_fields_set:
        raise ApiError(400, "immutable_field", "Field 'kind' cannot be changed")

    changes = payload.model_dump(exclude_unset=True, exclude={"kind"})
    final_name = changes.get("name", resource.name)
    final_value = _validate_value(
        resource.kind, changes.get("value", resource.value), network
    )
    final_via = changes.get("via_peer_id", resource.via_peer_id)
    final_enabled = changes.get("enabled", resource.enabled)
    final_group_ids = changes.get(
        "resource_group_ids", resource.resource_group_ids
    )

    _validate_via_peer(db, network_id, final_via)
    groups = _get_resource_groups(db, network_id, final_group_ids)
    if final_name != resource.name:
        _check_name(db, network_id, final_name, exclude_id=resource_id)
    _check_conflicts(
        db,
        network_id,
        resource.kind,
        final_value,
        final_enabled,
        exclude_id=resource_id,
    )

    resource.name = final_name
    resource.value = final_value
    resource.via_peer_id = final_via
    resource.enabled = final_enabled
    if "description" in changes:
        resource.description = changes["description"]
    if "resource_group_ids" in changes:
        resource.resource_groups = groups

    bump_state_version(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "resource_name_conflict", "Resource with this name already exists"
        ) from exc
    db.refresh(resource)
    return resource


def delete_resource(db: Session, network_id: int, resource_id: int) -> None:
    resource = get_resource(db, network_id, resource_id)
    network = get_network_or_404(db, network_id)
    policy_ref = (
        db.query(models.Policy)
        .filter(
            models.Policy.destination_type == "resource",
            models.Policy.resource_id == resource_id,
        )
        .first()
    )
    if policy_ref:
        raise ApiError(
            409, "resource_in_use", "Resource is used by a policy"
        )
    db.execute(
        delete(models.ResourceGroupMember).where(
            models.ResourceGroupMember.resource_id == resource_id
        )
    )
    bump_state_version(network)
    db.delete(resource)
    db.commit()


def list_resource_groups(
    db: Session, network_id: int, *, limit: int, offset: int
) -> tuple[list[models.ResourceGroup], int]:
    get_network_or_404(db, network_id)
    query = db.query(models.ResourceGroup).filter(
        models.ResourceGroup.network_id == network_id
    )
    total = query.count()
    items = (
        query.order_by(models.ResourceGroup.id).offset(offset).limit(limit).all()
    )
    return items, total


def create_resource_group(
    db: Session, network_id: int, payload: schemas.ResourceGroupCreate
) -> models.ResourceGroup:
    get_network_or_404(db, network_id)
    _check_group_name(db, network_id, payload.name)
    group = models.ResourceGroup(
        network_id=network_id,
        name=payload.name,
        description=payload.description,
    )
    db.add(group)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409,
            "resource_group_name_conflict",
            "Resource group with this name already exists",
        ) from exc
    db.refresh(group)
    return group


def update_resource_group(
    db: Session,
    network_id: int,
    group_id: int,
    payload: schemas.ResourceGroupUpdate,
) -> models.ResourceGroup:
    group = _get_group(db, network_id, group_id)
    changes = payload.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"] != group.name:
        _check_group_name(
            db, network_id, changes["name"], exclude_id=group_id
        )
        group.name = changes["name"]
    if "description" in changes:
        group.description = changes["description"]
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409,
            "resource_group_name_conflict",
            "Resource group with this name already exists",
        ) from exc
    db.refresh(group)
    return group


def delete_resource_group(
    db: Session, network_id: int, group_id: int
) -> None:
    group = _get_group(db, network_id, group_id)
    policy_ref = (
        db.query(models.Policy)
        .filter(
            models.Policy.destination_type == "resource_group",
            models.Policy.resource_group_id == group_id,
        )
        .first()
    )
    if policy_ref:
        raise ApiError(
            409,
            "resource_group_in_use",
            "Resource group is used by a policy",
        )
    db.execute(
        delete(models.ResourceGroupMember).where(
            models.ResourceGroupMember.resource_group_id == group_id
        )
    )
    db.delete(group)
    db.commit()
