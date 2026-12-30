"""Agent update info schema."""

from pydantic import BaseModel


class AgentUpdateInfo(BaseModel):
    version: str
    sha256: str
    size: int
    download_url: str
