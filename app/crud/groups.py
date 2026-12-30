"""Group CRUD logic."""

from sqlalchemy import delete, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud.common import bump_state_version, get_network_or_404, get_scoped_or_404
from app.errors import ApiError


def _get_group(db: Session, network_id: int, group_id: int) -> models.Group:
    return get_scoped_or_404(
        db,
        models.Group,
        network_id,
        group_id,
        code="group_not_found",
        detail="Group not found",
    )


def _check_name(
    db: Session, network_id: int, name: str, exclude_id: int | None = None
) -> None:
    query = db.query(models.Group).filter(
        models.Group.network_id == network_id, models.Group.name == name
    )
    if exclude_id is not None:
        query = query.filter(models.Group.id != exclude_id)
    if query.first():
        raise ApiError(
            409, "group_name_conflict", "Group with this name already exists"
        )


def list_groups(
    db: Session, network_id: int, *, limit: int, offset: int
) -> tuple[list[models.Group], int]:
    get_network_or_404(db, network_id)
    query = db.query(models.Group).filter(
        models.Group.network_id == network_id
    )
    total = query.count()
    items = (
        query.order_by(models.Group.id).offset(offset).limit(limit).all()
    )
    return items, total


def create_group(
    db: Session, network_id: int, payload: schemas.GroupCreate
) -> models.Group:
    get_network_or_404(db, network_id)
    _check_name(db, network_id, payload.name)
    group = models.Group(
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
            409, "group_name_conflict", "Group with this name already exists"
        ) from exc
    db.refresh(group)
    return group


def update_group(
    db: Session, network_id: int, group_id: int, payload: schemas.GroupUpdate
) -> models.Group:
    group = _get_group(db, network_id, group_id)
    network = get_network_or_404(db, network_id)
    changes = payload.model_dump(exclude_unset=True)

    if "name" in changes and changes["name"] != group.name:
        _check_name(db, network_id, changes["name"], exclude_id=group_id)
        group.name = changes["name"]
        bump_state_version(network)

    if "description" in changes:
        group.description = changes["description"]

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409, "group_name_conflict", "Group with this name already exists"
        ) from exc
    db.refresh(group)
    return group


def delete_group(db: Session, network_id: int, group_id: int) -> None:
    group = _get_group(db, network_id, group_id)
    network = get_network_or_404(db, network_id)

    policy_ref = (
        db.query(models.Policy)
        .filter(
            or_(
                models.Policy.source_group_id == group_id,
                models.Policy.dest_group_id == group_id,
            )
        )
        .first()
    )
    setup_key_ref = (
        db.query(models.SetupKey)
        .filter(models.SetupKey.default_group_id == group_id)
        .first()
    )
    route_ref = (
        db.query(models.RouteGroup)
        .filter(models.RouteGroup.group_id == group_id)
        .first()
    )
    if policy_ref or setup_key_ref or route_ref:
        raise ApiError(
            409, "group_in_use", "Group is used by a policy, setup key or route"
        )

    peer_ids = [
        row[0]
        for row in db.query(models.NodeGroup.node_id)
        .filter(models.NodeGroup.group_id == group_id)
        .all()
    ]
    db.execute(
        delete(models.NodeGroup).where(models.NodeGroup.group_id == group_id)
    )
    if peer_ids:
        bump_state_version(network)
    db.delete(group)
    db.commit()
