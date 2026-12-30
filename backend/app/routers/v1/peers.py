
"""Peer administration endpoints for the v1 API."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.crud.common import get_network_or_404
from app.database import get_db
from app.deps import require_network_read, require_network_write, require_network_write_step_up

router = APIRouter()


@router.get("", response_model=schemas.Page[schemas.PeerOut])
def list_peers(
    network_id: int,
    status_filter: schemas.PeerStatus | None = Query(default=None, alias="status"),
    group_id: int | None = Query(default=None, ge=1),
    role: Literal["lighthouse", "relay", "exit_node"] | None = None,
    q: str | None = Query(default=None, max_length=64),
    include_revoked: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    items, total = crud.peers.list_peers(
        db,
        network_id,
        limit=limit,
        offset=offset,
        status=status_filter,
        group_id=group_id,
        role=role,
        q=q,
        include_revoked=include_revoked,
    )
    return schemas.Page[schemas.PeerOut](
        items=items, total=total, limit=limit, offset=offset
    )


@router.get("/{peer_id}", response_model=schemas.PeerOut)
def get_peer(
    network_id: int,
    peer_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    return crud.peers.get_peer(db, network_id, peer_id)


@router.get("/{peer_id}/config", response_model=schemas.AgentStateResponse)
def get_peer_config(
    network_id: int,
    peer_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    peer = crud.peers.get_peer(db, network_id, peer_id)
    network = get_network_or_404(db, network_id)
    return crud.state.compile_desired_state(db, network, peer)


@router.get("/{peer_id}/logs", response_model=schemas.PeerLogsOut)
def get_peer_logs(
    network_id: int,
    peer_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_read),
):
    peer = crud.peers.get_peer(db, network_id, peer_id)
    lines = [str(line) for line in (peer.agent_logs or [])]
    return schemas.PeerLogsOut(peer_id=peer.id, lines=lines)


@router.patch("/{peer_id}", response_model=schemas.PeerOut)
def update_peer(
    network_id: int,
    peer_id: int,
    payload: schemas.PeerUpdate,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    peer = crud.peers.update_peer(db, network_id, peer_id, payload)
    crud.audit.record_event(
        db,
        user=admin,
        action="peer.update",
        object_type="peer",
        object_id=peer_id,
        network_id=network_id,
        details={"name": peer.name, "fields": sorted(payload.model_fields_set)},
    )
    return peer


@router.post("/{peer_id}/disable", response_model=schemas.PeerOut)
def disable_peer(
    network_id: int,
    peer_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    peer = crud.peers.disable_peer(db, network_id, peer_id)
    crud.audit.record_event(
        db, user=admin, action="peer.disable", object_type="peer",
        object_id=peer_id, network_id=network_id, details={"name": peer.name},
    )
    return peer


@router.post("/{peer_id}/enable", response_model=schemas.PeerOut)
def enable_peer(
    network_id: int,
    peer_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    peer = crud.peers.enable_peer(db, network_id, peer_id)
    crud.audit.record_event(
        db, user=admin, action="peer.enable", object_type="peer",
        object_id=peer_id, network_id=network_id, details={"name": peer.name},
    )
    return peer


@router.post("/{peer_id}/rotate-token", response_model=schemas.PeerTokenOut)
def rotate_peer_token(
    network_id: int,
    peer_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write_step_up),
):
    token = crud.peers.rotate_peer_token(db, network_id, peer_id)
    crud.audit.record_event(
        db, user=admin, action="peer.rotate_token", object_type="peer",
        object_id=peer_id, network_id=network_id,
    )
    return schemas.PeerTokenOut(agent_token=token)


@router.post(
    "/{peer_id}/reissue-cert",
    response_model=schemas.PeerOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def reissue_peer_certificate(
    network_id: int,
    peer_id: int,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write),
):
    peer = crud.peers.reissue_peer_certificate(db, network_id, peer_id)
    crud.audit.record_event(
        db, user=admin, action="peer.reissue_cert", object_type="peer",
        object_id=peer_id, network_id=network_id, details={"name": peer.name},
    )
    return peer


@router.delete("/{peer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_peer(
    network_id: int,
    peer_id: int,
    permanent: bool = Query(default=False),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_network_write_step_up),
):
    peer = crud.peers.get_peer(db, network_id, peer_id)
    name = peer.name
    if permanent:
        crud.peers.purge_peer(db, network_id, peer_id)
        action = "peer.purge"
    else:
        crud.peers.revoke_peer(db, network_id, peer_id)
        action = "peer.revoke"
    crud.audit.record_event(
        db, user=admin, action=action, object_type="peer",
        object_id=peer_id, network_id=network_id, details={"name": name},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
