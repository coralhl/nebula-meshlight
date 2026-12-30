"""Shared helpers for CRUD services."""

from sqlalchemy.orm import Session

from app import models
from app.errors import ApiError


def bump_state_version(network: models.Network) -> None:
    """Increment the network desired-state version in the current transaction."""
    network.state_version += 1


def get_network_or_404(db: Session, network_id: int) -> models.Network:
    network = db.get(models.Network, network_id)
    if not network:
        raise ApiError(404, "network_not_found", "Network not found")
    return network


def get_scoped_or_404(
    db: Session,
    model,
    network_id: int,
    object_id: int,
    *,
    code: str,
    detail: str,
):
    obj = (
        db.query(model)
        .filter(model.id == object_id, model.network_id == network_id)
        .first()
    )
    if not obj:
        raise ApiError(404, code, detail)
    return obj


def get_groups_in_network(
    db: Session, network_id: int, group_ids: list[int]
) -> list[models.Group]:
    """Resolve group ids and fail if any group is outside the network."""
    unique_ids = sorted(set(group_ids))
    if not unique_ids:
        return []
    groups = (
        db.query(models.Group)
        .filter(
            models.Group.network_id == network_id,
            models.Group.id.in_(unique_ids),
        )
        .all()
    )
    groups_by_id = {group.id: group for group in groups}
    missing = [group_id for group_id in unique_ids if group_id not in groups_by_id]
    if missing:
        raise ApiError(
            400,
            "group_not_in_network",
            f"Groups not found in network: {missing}",
        )
    return [groups_by_id[group_id] for group_id in unique_ids]
