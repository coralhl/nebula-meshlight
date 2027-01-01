"""Agent API endpoints: enroll, heartbeat and desired state."""

from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.orm import Session

from app import crud, models, schemas
from app.database import get_db
from app.deps import get_current_agent
from app.errors import ApiError

router = APIRouter()


def _etag_matches(header: str, state_hash: str) -> bool:
    for part in header.split(","):
        token = part.strip()
        if token == "*":
            return True
        if token.startswith("W/"):
            token = token[2:].strip()
        token = token.strip('"')
        if token == state_hash:
            return True
    return False


@router.post(
    "/enroll",
    response_model=schemas.EnrollResponse,
    status_code=status.HTTP_201_CREATED,
)
def enroll(payload: schemas.EnrollRequest, db: Session = Depends(get_db)):
    peer, raw_token, state = crud.agent.enroll(db, payload)
    crud.audit.record_event(
        db,
        username="agent",
        action="peer.enroll",
        object_type="peer",
        object_id=peer.id,
        network_id=peer.network_id,
        details={"name": peer.name, "ip": peer.ip, "hostname": peer.hostname},
    )
    return schemas.EnrollResponse(
        peer_id=peer.id,
        network_id=peer.network_id,
        agent_token=raw_token,
        state=state,
    )


@router.post("/heartbeat", response_model=schemas.HeartbeatResponse)
def heartbeat(
    payload: schemas.HeartbeatRequest,
    peer: models.Node = Depends(get_current_agent),
    db: Session = Depends(get_db),
):
    return crud.agent.heartbeat(db, peer, payload)


@router.get("/updates", response_model=schemas.AgentUpdateInfo)
def agent_updates(
    peer: models.Node = Depends(get_current_agent),
    db: Session = Depends(get_db),
):
    release_info = crud.rollouts.get_agent_update_info(db, peer, only_active=False)
    if release_info is not None:
        return release_info
    info = crud.updates.get_agent_binary_info()
    if not info.get("installed") or not info.get("sha256"):
        raise ApiError(404, "agent_binary_missing", "Agent binary is not available")
    return schemas.AgentUpdateInfo(
        version=info["installed"],
        sha256=info["sha256"],
        size=info["size"] or 0,
        download_url="/downloads/nebula-agent",
    )


@router.get("/info", response_model=schemas.AgentInfoResponse)
def agent_info(
    peer: models.Node = Depends(get_current_agent),
    db: Session = Depends(get_db),
):
    return crud.agent.get_info(db, peer)


@router.get("/state", response_model=schemas.AgentStateResponse)
def get_state(
    response: Response,
    if_none_match: str | None = Header(default=None, alias="If-None-Match"),
    peer: models.Node = Depends(get_current_agent),
    db: Session = Depends(get_db),
):
    state = crud.agent.get_state(db, peer)
    etag = f'"{state.state_hash}"'
    headers = {"ETag": etag, "Cache-Control": "no-store"}
    if if_none_match and _etag_matches(if_none_match, state.state_hash):
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers=headers)
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = "no-store"
    return state
