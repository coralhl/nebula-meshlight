"""Route CRUD logic."""

import ipaddress

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud.common import (
    bump_state_version,
    get_groups_in_network,
    get_network_or_404,
    get_scoped_or_404,
)
from app.errors import ApiError

ALL_IPV4 = ipaddress.IPv4Network("0.0.0.0/0")


def _get_route(db: Session, network_id: int, route_id: int) -> models.Route:
    return get_scoped_or_404(
        db,
        models.Route,
        network_id,
        route_id,
        code="route_not_found",
        detail="Route not found",
    )


def _check_name(
    db: Session, network_id: int, name: str, exclude_id: int | None = None
) -> None:
    query = db.query(models.Route).filter(
        models.Route.network_id == network_id, models.Route.name == name
    )
    if exclude_id is not None:
        query = query.filter(models.Route.id != exclude_id)
    if query.first():
        raise ApiError(
            409, "route_name_conflict", "Route with this name already exists"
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


def _validate_kind_fields(
    kind: str, cidr: str | None, group_ids: list[int]
) -> None:
    if kind == "subnet":
        if cidr is None:
            raise ApiError(
                422,
                "validation_error",
                "Validation failed",
                fields={"cidr": "Subnet route requires cidr"},
            )
        if ipaddress.IPv4Network(cidr, strict=True) == ALL_IPV4:
            raise ApiError(
                422,
                "validation_error",
                "Validation failed",
                fields={"cidr": "Subnet route cannot be 0.0.0.0/0"},
            )
    elif kind == "exit":
        if cidr is not None:
            raise ApiError(
                422,
                "validation_error",
                "Validation failed",
                fields={"cidr": "Exit route must have cidr=null"},
            )
        if not group_ids:
            raise ApiError(
                422,
                "validation_error",
                "Validation failed",
                fields={"group_ids": "Exit route requires distribution groups"},
            )
    else:
        raise ApiError(
            422,
            "validation_error",
            "Validation failed",
            fields={"kind": "Unknown route kind"},
        )


def _effective_cidr(kind: str, cidr: str | None) -> ipaddress.IPv4Network:
    if kind == "exit":
        return ALL_IPV4
    return ipaddress.IPv4Network(cidr, strict=True)


def _distribution_overlaps(a: list[int], b: list[int]) -> bool:
    return not a or not b or bool(set(a) & set(b))


def _check_conflicts(
    db: Session,
    network_id: int,
    kind: str,
    cidr: str | None,
    group_ids: list[int],
    exclude_id: int | None = None,
) -> None:
    effective = _effective_cidr(kind, cidr)
    query = db.query(models.Route).filter(
        models.Route.network_id == network_id,
        models.Route.enabled.is_(True),
    )
    if exclude_id is not None:
        query = query.filter(models.Route.id != exclude_id)
    for existing in query.all():
        existing_groups = existing.group_ids
        if not _distribution_overlaps(group_ids, existing_groups):
            continue
        existing_cidr = _effective_cidr(existing.kind, existing.cidr)
        if effective.overlaps(existing_cidr):
            raise ApiError(
                409,
                "route_conflict",
                "Route conflicts with another enabled route",
            )


def list_routes(
    db: Session, network_id: int, *, limit: int, offset: int
) -> tuple[list[models.Route], int]:
    get_network_or_404(db, network_id)
    query = db.query(models.Route).filter(
        models.Route.network_id == network_id
    )
    total = query.count()
    items = query.order_by(models.Route.id).offset(offset).limit(limit).all()
    return items, total


def create_route(
    db: Session, network_id: int, payload: schemas.RouteCreate
) -> models.Route:
    network = get_network_or_404(db, network_id)
    _validate_kind_fields(payload.kind, payload.cidr, payload.group_ids)

    if payload.kind == "subnet":
        route_net = ipaddress.IPv4Network(payload.cidr, strict=True)
        if route_net.overlaps(ipaddress.IPv4Network(network.cidr, strict=True)):
            raise ApiError(
                400,
                "route_cidr_overlaps_network",
                "Route CIDR overlaps the overlay network CIDR",
            )

    _validate_via_peer(db, network_id, payload.via_peer_id)
    groups = get_groups_in_network(db, network_id, payload.group_ids)
    _check_name(db, network_id, payload.name)
    _check_conflicts(
        db,
        network_id,
        payload.kind,
        payload.cidr,
        payload.group_ids,
    )

    route = models.Route(
        network_id=network_id,
        name=payload.name,
        description=payload.description,
        kind=payload.kind,
        cidr=payload.cidr,
        via_peer_id=payload.via_peer_id,
        enabled=payload.enabled,
    )
    route.groups = groups
    db.add(route)
    bump_state_version(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "route_name_conflict", "Route with this name already exists"
        ) from exc
    db.refresh(route)
    return route


def update_route(
    db: Session,
    network_id: int,
    route_id: int,
    payload: schemas.RouteUpdate,
) -> models.Route:
    route = _get_route(db, network_id, route_id)
    network = get_network_or_404(db, network_id)

    for field in ("kind", "network_id"):
        if field in payload.model_fields_set:
            raise ApiError(
                400, "immutable_field", f"Field '{field}' cannot be changed"
            )

    changes = payload.model_dump(exclude_unset=True, exclude={"kind", "network_id"})
    final_kind = route.kind
    final_cidr = changes.get("cidr", route.cidr)
    final_via = changes.get("via_peer_id", route.via_peer_id)
    final_groups = changes.get("group_ids", route.group_ids)
    final_name = changes.get("name", route.name)
    final_enabled = changes.get("enabled", route.enabled)

    _validate_kind_fields(final_kind, final_cidr, final_groups)
    if final_kind == "subnet" and final_cidr is not None:
        route_net = ipaddress.IPv4Network(final_cidr, strict=True)
        if route_net.overlaps(ipaddress.IPv4Network(network.cidr, strict=True)):
            raise ApiError(
                400,
                "route_cidr_overlaps_network",
                "Route CIDR overlaps the overlay network CIDR",
            )

    _validate_via_peer(db, network_id, final_via)
    groups = get_groups_in_network(db, network_id, final_groups)
    if final_name != route.name:
        _check_name(db, network_id, final_name, exclude_id=route_id)
    if final_enabled:
        _check_conflicts(
            db,
            network_id,
            final_kind,
            final_cidr,
            final_groups,
            exclude_id=route_id,
        )

    for field in ("name", "description"):
        if field in changes:
            setattr(route, field, changes[field])
    route.cidr = final_cidr
    route.via_peer_id = final_via
    route.enabled = final_enabled
    if "group_ids" in changes:
        route.groups = groups

    bump_state_version(network)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "route_name_conflict", "Route with this name already exists"
        ) from exc
    db.refresh(route)
    return route


def delete_route(db: Session, network_id: int, route_id: int) -> None:
    route = _get_route(db, network_id, route_id)
    network = get_network_or_404(db, network_id)
    db.execute(
        delete(models.RouteGroup).where(models.RouteGroup.route_id == route_id)
    )
    bump_state_version(network)
    db.delete(route)
    db.commit()
