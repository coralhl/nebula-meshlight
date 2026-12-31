"""Agent update and staged rollout schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .common import SchemaModel


class AgentUpdateInfo(BaseModel):
    version: str
    sha256: str
    size: int
    download_url: str
    manifest: str | None = None
    manifest_signature: str | None = None
    release_id: int | None = None


class ReleaseArtifactOut(BaseModel):
    os: str
    arch: str
    filename: str
    sha256: str
    size: int


class AgentReleaseOut(BaseModel):
    id: int
    version: str
    manifest_sha256: str
    published_at: str | None = None
    created_at: datetime
    created_by: str | None = None
    artifacts: list[ReleaseArtifactOut] = Field(default_factory=list)


class ReleaseCreate(SchemaModel):
    manifest: str = Field(min_length=1, max_length=1_000_000)
    signature: str = Field(min_length=1, max_length=1024)


class ReleaseScanResult(BaseModel):
    releases: list[AgentReleaseOut] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class GithubReleaseOut(BaseModel):
    tag: str
    version: str
    name: str | None = None
    published_at: str | None = None
    prerelease: bool = False
    downloadable: bool = False
    downloaded: bool = False
    registered: bool = False
    assets: list[str] = Field(default_factory=list)


RolloutStatus = Literal["active", "paused", "completed", "rolled_back"]
RolloutTargetState = Literal["pending", "updated", "failed"]


class RolloutProgress(BaseModel):
    total: int = Field(ge=0)
    pending: int = Field(ge=0)
    updated: int = Field(ge=0)
    failed: int = Field(ge=0)


class RolloutTargetOut(BaseModel):
    peer_id: int
    peer_name: str | None = None
    network_id: int
    state: RolloutTargetState
    last_error: str | None = None


class AgentRolloutOut(BaseModel):
    id: int
    status: RolloutStatus
    release_id: int
    release_version: str
    previous_release_id: int | None = None
    previous_release_version: str | None = None
    network_id: int | None = None
    network_name: str | None = None
    group_id: int | None = None
    group_name: str | None = None
    canary_percent: int = Field(ge=1, le=100)
    pause_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    paused_at: datetime | None = None
    completed_at: datetime | None = None
    progress: RolloutProgress
    targets: list[RolloutTargetOut] = Field(default_factory=list)


class RolloutCreate(SchemaModel):
    release_id: int = Field(ge=1)
    network_id: int | None = Field(default=None, ge=1)
    group_id: int | None = Field(default=None, ge=1)
    canary_percent: int = Field(default=10, ge=1, le=100)
    previous_release_id: int | None = Field(default=None, ge=1)


class RolloutPreviewCandidateOut(BaseModel):
    peer_id: int
    peer_name: str
    network_id: int
    network_name: str | None = None
    os: str | None = None
    arch: str | None = None
    agent_version: str | None = None
    already_on_release: bool


class RolloutPreviewOut(BaseModel):
    release_id: int
    release_version: str
    network_id: int | None = None
    network_name: str | None = None
    group_id: int | None = None
    group_name: str | None = None
    canary_percent: int = Field(ge=1, le=100)
    candidate_count: int = Field(ge=0)
    canary_count: int = Field(ge=0)
    unsupported_count: int = Field(ge=0)
    previous_release_id: int | None = None
    previous_release_version: str | None = None
    active_rollout_id: int | None = None
    candidates: list[RolloutPreviewCandidateOut] = Field(default_factory=list)
