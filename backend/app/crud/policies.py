"""Policy CRUD logic."""

from dataclasses import dataclass
from typing import Literal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models, schemas
from app.crud.common import (
    bump_state_version,
    get_network_or_404,
    get_scoped_or_404,
)
from app.errors import ApiError
from app.schemas import policy as policy_schemas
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


_TargetType = Literal["peer", "resource"]
_PairKey = tuple[int, _TargetType, int]
_Grant = tuple[str, tuple[str, ...]]


@dataclass(frozen=True)
class _PolicyRuleSpec:
    enabled: bool
    source_group_id: int | None
    destination_type: str
    dest_group_id: int | None
    resource_id: int | None
    resource_group_id: int | None
    proto: str
    ports: tuple[str, ...]


def _spec_from_model(policy: models.Policy) -> _PolicyRuleSpec:
    return _PolicyRuleSpec(
        enabled=bool(policy.enabled),
        source_group_id=policy.source_group_id,
        destination_type=policy.destination_type,
        dest_group_id=policy.dest_group_id,
        resource_id=policy.resource_id,
        resource_group_id=policy.resource_group_id,
        proto=policy.proto,
        ports=tuple(policy.ports or ()),
    )


def _spec_from_create(payload: policy_schemas.PolicyCreate) -> _PolicyRuleSpec:
    return _PolicyRuleSpec(
        enabled=payload.enabled,
        source_group_id=payload.source_group_id,
        destination_type=payload.destination_type,
        dest_group_id=payload.dest_group_id,
        resource_id=payload.resource_id,
        resource_group_id=payload.resource_group_id,
        proto=payload.proto,
        ports=tuple(payload.ports),
    )


def _collect_policy_grants(
    specs: list[_PolicyRuleSpec],
    active_peers: list[models.Node],
    enabled_resources: list[models.Resource],
    peer_group_ids: dict[int, set[int]],
    resource_group_members: dict[int, list[int]],
) -> dict[_PairKey, set[_Grant]]:
    grants: dict[_PairKey, set[_Grant]] = {}
    for spec in specs:
        if not spec.enabled:
            continue
        sources = [
            peer
            for peer in active_peers
            if spec.source_group_id is None
            or spec.source_group_id in peer_group_ids[peer.id]
        ]
        if not sources:
            continue

        grant = (spec.proto, spec.ports)
        if spec.destination_type == "peer_group":
            destinations = [
                peer
                for peer in active_peers
                if spec.dest_group_id is None
                or spec.dest_group_id in peer_group_ids[peer.id]
            ]
            for source in sources:
                for dest in destinations:
                    if source.id == dest.id:
                        continue
                    key: _PairKey = (source.id, "peer", dest.id)
                    grants.setdefault(key, set()).add(grant)
            continue

        if spec.destination_type == "resource":
            targets = [
                resource
                for resource in enabled_resources
                if resource.id == spec.resource_id
            ]
        else:
            member_ids = set(
                resource_group_members.get(spec.resource_group_id, [])
            )
            targets = [
                resource
                for resource in enabled_resources
                if resource.id in member_ids
            ]
        for source in sources:
            for resource in targets:
                if source.id == resource.via_peer_id:
                    continue
                key = (source.id, "resource", resource.id)
                grants.setdefault(key, set()).add(grant)
    return grants


def _summarize_grants(grants: set[_Grant]) -> tuple[str, list[str]]:
    if len(grants) == 1:
        proto, ports = next(iter(grants))
        return proto, list(ports)
    return "any", []


def _build_preview_links(
    pair_keys: set[_PairKey],
    grants: dict[_PairKey, set[_Grant]],
    peers_by_id: dict[int, models.Node],
    resources_by_id: dict[int, models.Resource],
) -> list[policy_schemas.PolicyPreviewLinkOut]:
    links: list[policy_schemas.PolicyPreviewLinkOut] = []
    for source_id, target_type, target_id in pair_keys:
        source = peers_by_id.get(source_id)
        if source is None:
            continue
        via_peer_id: int | None = None
        if target_type == "peer":
            target_peer = peers_by_id.get(target_id)
            if target_peer is None:
                continue
            target_name = target_peer.name
        else:
            resource = resources_by_id.get(target_id)
            if resource is None:
                continue
            target_name = resource.name
            via_peer_id = resource.via_peer_id
        proto, ports = _summarize_grants(grants[(source_id, target_type, target_id)])
        links.append(
            policy_schemas.PolicyPreviewLinkOut(
                source_peer_id=source.id,
                source_peer_name=source.name,
                target_type=target_type,
                target_id=target_id,
                target_name=target_name,
                via_peer_id=via_peer_id,
                proto=proto,
                ports=ports,
            )
        )
    links.sort(
        key=lambda item: (
            item.source_peer_name,
            item.target_name,
            item.target_type,
            item.target_id,
            item.source_peer_id,
        )
    )
    return links


def _label_for_id(
    value: int | None,
    names: dict[int, str],
) -> str:
    if value is None:
        return "any"
    return names.get(value, f"#{value}")


def preview_policy_impact(
    db: Session,
    network_id: int,
    payload: policy_schemas.PolicyPreviewRequest,
) -> policy_schemas.PolicyPreviewOut:
    """Simulate create/update/delete without mutating ORM objects or committing."""
    get_network_or_404(db, network_id)
    policies = (
        db.query(models.Policy)
        .filter(models.Policy.network_id == network_id)
        .order_by(models.Policy.id)
        .all()
    )
    current_specs = [_spec_from_model(policy) for policy in policies]

    target_source_group_id: int | None
    target_dest_type: str
    target_dest_group_id: int | None
    target_resource_id: int | None
    target_resource_group_id: int | None

    if payload.mode == "create":
        candidate = payload.policy
        assert candidate is not None
        _check_name(db, network_id, candidate.name)
        _validate_group_ref(
            db, network_id, candidate.source_group_id, "source_group_id"
        )
        _validate_destination(
            db,
            network_id,
            candidate.destination_type,
            candidate.dest_group_id,
            candidate.resource_id,
            candidate.resource_group_id,
        )
        after_specs = current_specs + [_spec_from_create(candidate)]
        target_source_group_id = candidate.source_group_id
        target_dest_type = candidate.destination_type
        target_dest_group_id = candidate.dest_group_id
        target_resource_id = candidate.resource_id
        target_resource_group_id = candidate.resource_group_id
    elif payload.mode == "update":
        assert payload.policy_id is not None and payload.policy is not None
        _get_policy(db, network_id, payload.policy_id)
        candidate = payload.policy
        _check_name(
            db, network_id, candidate.name, exclude_id=payload.policy_id
        )
        _validate_group_ref(
            db, network_id, candidate.source_group_id, "source_group_id"
        )
        _validate_destination(
            db,
            network_id,
            candidate.destination_type,
            candidate.dest_group_id,
            candidate.resource_id,
            candidate.resource_group_id,
        )
        after_specs = [
            _spec_from_model(policy)
            for policy in policies
            if policy.id != payload.policy_id
        ] + [_spec_from_create(candidate)]
        target_source_group_id = candidate.source_group_id
        target_dest_type = candidate.destination_type
        target_dest_group_id = candidate.dest_group_id
        target_resource_id = candidate.resource_id
        target_resource_group_id = candidate.resource_group_id
    else:
        assert payload.policy_id is not None
        existing_target = _get_policy(db, network_id, payload.policy_id)
        after_specs = [
            _spec_from_model(policy)
            for policy in policies
            if policy.id != payload.policy_id
        ]
        target_source_group_id = existing_target.source_group_id
        target_dest_type = existing_target.destination_type
        target_dest_group_id = existing_target.dest_group_id
        target_resource_id = existing_target.resource_id
        target_resource_group_id = existing_target.resource_group_id

    all_peers = (
        db.query(models.Node)
        .filter(models.Node.network_id == network_id)
        .order_by(models.Node.id)
        .all()
    )
    active_peers = [peer for peer in all_peers if peer.status == "active"]
    peers_by_id = {peer.id: peer for peer in all_peers}
    peer_group_ids = {
        peer.id: set(peer.group_ids) for peer in active_peers
    }

    groups = (
        db.query(models.Group)
        .filter(models.Group.network_id == network_id)
        .all()
    )
    group_names = {group.id: group.name for group in groups}
    resource_groups = (
        db.query(models.ResourceGroup)
        .filter(models.ResourceGroup.network_id == network_id)
        .all()
    )
    resource_group_names = {
        group.id: group.name for group in resource_groups
    }

    all_resources = (
        db.query(models.Resource)
        .filter(models.Resource.network_id == network_id)
        .order_by(models.Resource.id)
        .all()
    )
    enabled_resources = [
        resource for resource in all_resources if resource.enabled
    ]
    resources_by_id = {resource.id: resource for resource in all_resources}

    resource_group_members: dict[int, list[int]] = {}
    member_rows = (
        db.query(
            models.ResourceGroupMember.resource_group_id,
            models.ResourceGroupMember.resource_id,
        )
        .join(
            models.ResourceGroup,
            models.ResourceGroup.id
            == models.ResourceGroupMember.resource_group_id,
        )
        .filter(models.ResourceGroup.network_id == network_id)
        .all()
    )
    for group_id, resource_id in member_rows:
        resource_group_members.setdefault(group_id, []).append(resource_id)

    current_grants = _collect_policy_grants(
        current_specs,
        active_peers,
        enabled_resources,
        peer_group_ids,
        resource_group_members,
    )
    after_grants = _collect_policy_grants(
        after_specs,
        active_peers,
        enabled_resources,
        peer_group_ids,
        resource_group_members,
    )
    current_pairs = set(current_grants)
    after_pairs = set(after_grants)

    added_links = _build_preview_links(
        after_pairs - current_pairs,
        after_grants,
        peers_by_id,
        resources_by_id,
    )
    removed_links = _build_preview_links(
        current_pairs - after_pairs,
        current_grants,
        peers_by_id,
        resources_by_id,
    )

    affected_ids: set[int] = set()
    for link in added_links + removed_links:
        affected_ids.add(link.source_peer_id)
        if link.target_type == "peer":
            affected_ids.add(link.target_id)
        if link.via_peer_id is not None:
            affected_ids.add(link.via_peer_id)
    affected_peers = sorted(
        (
            peers_by_id[peer_id]
            for peer_id in affected_ids
            if peer_id in peers_by_id
        ),
        key=lambda peer: (peer.name, peer.id),
    )

    if target_dest_type == "resource":
        target_resources = [
            resource
            for resource in all_resources
            if resource.id == target_resource_id
        ]
    elif target_dest_type == "resource_group":
        member_ids = set(
            resource_group_members.get(target_resource_group_id, [])
        )
        target_resources = [
            resource
            for resource in all_resources
            if resource.id in member_ids
        ]
    else:
        target_resources = []
    target_resources.sort(key=lambda resource: (resource.name, resource.id))

    if target_dest_type == "peer_group":
        destination_label = _label_for_id(target_dest_group_id, group_names)
    elif target_dest_type == "resource":
        destination_label = (
            resources_by_id[target_resource_id].name
            if target_resource_id in resources_by_id
            else f"#{target_resource_id}"
        )
    else:
        destination_label = _label_for_id(
            target_resource_group_id, resource_group_names
        )

    return policy_schemas.PolicyPreviewOut(
        mode=payload.mode,
        source_label=_label_for_id(target_source_group_id, group_names),
        destination_label=destination_label,
        affected_peers=[
            policy_schemas.PolicyPreviewPeerOut(
                id=peer.id, name=peer.name, ip=peer.ip
            )
            for peer in affected_peers
        ],
        resources=[
            policy_schemas.PolicyPreviewResourceOut(
                id=resource.id, name=resource.name, value=resource.value
            )
            for resource in target_resources
        ],
        added_links=added_links,
        removed_links=removed_links,
        total_links_after=len(after_pairs),
    )
